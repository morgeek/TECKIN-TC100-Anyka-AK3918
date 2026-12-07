#!/usr/bin/env python3
"""List the English strings of the web UI that www/i18n/fr.js must translate.

Sources: text nodes and placeholder/title/aria-label/data-message attributes
of www/*.html, the HTML that the page CGIs print, and the UI messages set from
the two main scripts (textContent/title/placeholder/... assignments).

Usage: src/webui/i18n-strings.py            print the strings, one per line
       src/webui/i18n-strings.py --missing  only those without a translation
       src/webui/i18n-strings.py --unused   entries of fr.js ("strings" keys and
                                            "untranslated") that nothing uses
The regression tests run --missing and --unused and fail on any output.

--unused is conservative: an entry is kept when the scanner above collects it,
when its text appears word for word in a source file of the web UI (pages,
CGIs, scripts and the C/shell programs that print UI text, also with HTML
entities decoded, JS \\u escapes decoded and whitespace folded), when it starts
with a literal that a script joins to a value ('Refused: ' + reason), or when
it is in RUNTIME below. Only the rest is reported.
"""
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WWW = ROOT / 'www'
ATTRS = ('placeholder', 'title', 'aria-label', 'data-message', 'data-content')
# CGIs whose output is JSON / plain text, or that only include helpers.
CGI_SKIP = {'action.cgi', 'state.cgi', 'func.cgi'}
JS_FILES = ('scripts/index.bundle.min.js', 'scripts/scripts.bundle.min.js')
JS_UI = re.compile(r'(?:textContent|innerText|title|placeholder|label)\s*[=(:]\s*'
                   r'"([^"\\]{3,140})"|(?:textContent|innerText|title|placeholder|label)\s*[=(:]\s*'
                   r"'([^'\\]{3,140})'")

# Labels kept in variables (actionLabel = 'Start') and ternaries of two
# messages (cond ? "High load" : "Online").
JS_LABEL = re.compile(r'(?:Label|Hint|Text|label|hint)\s*=\s*(?:"([^"\\]{2,140})"|'
                      r"'([^'\\]{2,140})')")
JS_TERNARY = re.compile(r'\?\s*"([A-Z][^"\\]{1,100})"\s*:\s*"([A-Za-z][^"\\]{1,100})"')


# --unused: where the UI texts can come from (www/i18n/fr.js itself excluded).
SOURCE_DIRS = ('www', 'src', 'controlscripts', 'v3', 'lib', 'scripts', 'config')
SEP = chr(0)   # between files: no text runs across two of them
SOURCE_EXT = {'.html', '.js', '.mjs', '.cgi', '.sh', '.c', '.h', '.py', '.conf', '.dist', '.json', ''}
# Texts that only exist once a script has put them together (prefix + value,
# words joined at run time) and therefore appear nowhere word for word. Keep
# an entry here rather than lose a translation; the test fails if one of these
# leaves fr.js, so the list stays in step.
RUNTIME = (
)


def norm(s):
    return ' '.join(s.split())


def wanted(s):
    return bool(s) and re.search(r'[A-Za-z]{2}', s) is not None


class Collector(HTMLParser):
    def __init__(self, out):
        super().__init__(convert_charrefs=True)
        self.out = out
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'pre', 'code', 'textarea'):
            self.skip += 1
        for k, v in attrs:
            if k in ATTRS and v and wanted(norm(v)):
                self.out.add(norm(v))

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'pre', 'code', 'textarea') and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and wanted(norm(data)):
            self.out.add(norm(data))


def strings():
    out = set()
    for page in sorted(WWW.glob('*.html')):
        Collector(out).feed(page.read_text(encoding='utf-8'))
    for cgi in sorted((WWW / 'cgi-bin').glob('*.cgi')):
        if cgi.name in CGI_SKIP:
            continue
        text = cgi.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'>([^<>$`{}"\'\\%&|;]{3,120})<', text):
            v = norm(m.group(1))
            if wanted(v) and not v.startswith(('/', '-')):
                out.add(v)
    for rel in JS_FILES:
        text = (WWW / rel).read_text(encoding='utf-8')
        found = [m.group(1) or m.group(2) for m in JS_UI.finditer(text)]
        found += [m.group(1) or m.group(2) for m in JS_LABEL.finditer(text)]
        for m in JS_TERNARY.finditer(text):
            found += [m.group(1), m.group(2)]
        for v in found:
            v = norm(v)
            if re.match(r'^[a-z-]+:[^;]*;', v):      # inline CSS
                continue
            if wanted(v) and not v.startswith(('cgi-bin', 'http', '#', '.', '/')):
                out.add(v)
    return sorted(out)


def load_fr():
    text = (WWW / 'i18n/fr.js').read_text(encoding='utf-8')
    return json.loads(text[text.index('{'):text.rindex('}') + 1])


def source_text():
    fr_js = (WWW / 'i18n/fr.js').resolve()
    parts = []
    for d in SOURCE_DIRS:
        for f in sorted((ROOT / d).rglob('*')):
            if not f.is_file() or f.suffix not in SOURCE_EXT or f.resolve() == fr_js:
                continue
            if 'node_modules' in f.parts:
                continue
            try:
                text = f.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            folded = norm(text)
            parts += [text, folded, html.unescape(folded)]
            if '\\u' in text:                       # "🌙 Night" in a script
                parts.append(js_unescape(folded))
    return SEP.join(parts)


def js_unescape(text):
    text = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), text)
    return text.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')


# A literal joined to a value at run time ('Refused: ' + reason): the entries
# that start with it are kept, whatever the value may be.
JS_PREFIX = re.compile(r'''(["'])([^"'\\\n]{4,120}?)\1\s*\+''')


def prefixes(src):
    out = set()
    for m in JS_PREFIX.finditer(src):
        p = norm(m.group(2))
        if len(p) >= 5 and re.search(r'[A-Za-z]{3}', p):
            out.add(p)
    return tuple(out)


def unused(items, fr):
    seen = set(items) | set(RUNTIME)
    src = source_text()
    pre = prefixes(src)
    keys = list(fr.get('strings', {})) + list(fr.get('untranslated', []))
    # a message with line breaks is written "...\n\n..." in a script
    return [k for k in keys if k not in seen and norm(k) not in src
            and k.replace('\n', '\\n') not in src and not norm(k).startswith(pre)]


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # a cp1252 console would crash
    items = strings()
    if '--unused' in sys.argv:
        items = unused(items, load_fr())
    elif '--missing' in sys.argv:
        fr = load_fr()
        known = fr.get('strings', {})
        ignore = set(fr.get('untranslated', []))
        items = [s for s in items if s not in known and s not in ignore]
    for s in items:
        print(s)


if __name__ == '__main__':
    main()
