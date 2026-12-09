# Translating the web UI

The web UI of the camera comes in six languages: English (the source), French, Spanish, German, Brazilian Portuguese
and Simplified Chinese. The French dictionary is the reference; the Spanish, German, pt-BR and
zh-CN dictionaries are **machine-made and a native review is very welcome**. You do not need a camera or a build
environment to fix a sentence: a text editor and a pull request on `main` are enough.

## How it works

- The pages (`www/*.html`, `www/cgi-bin/*`, the scripts in `www/scripts/`) are written in **English**. There is no
  string ID: the English sentence itself is the key.
- For any other language, `www/scripts/i18n.js` loads one dictionary, `www/i18n/<code>.js` (`fr`, `es`, `de`, `pt`,
  `zh`), and replaces every text node, `placeholder`, `title`, `aria-label` and confirmation message whose English
  text is a key of the dictionary. A `MutationObserver` does the same for what the scripts draw later.
- A dictionary has three parts:
  - `"strings"`: `"English text": "translation"`;
  - `"rules"`: `[regex, replacement]` pairs for messages built with numbers (`"^Running for (\\d+) h$"` ->
    `"... $1 h"`);
  - `"untranslated"`: English texts that are deliberately the same in this language (`"60 Hz"`, `"Codec"`).
- The list of languages is `LANGS` at the top of `www/scripts/i18n.js` (the only place). Each entry holds a stamp `v`
  that must equal the first 8 hex digits of the md5 of its dictionary: it makes the browser fetch the new file after
  an update.
- The language is chosen in the selector of the page, kept in the browser (`tc100_lang`), and on a first visit taken
  from the browser's language list.

## Fixing or reviewing a translation

1. Fork the repository and edit `www/i18n/<code>.js`. Keep the file UTF-8, LF line endings, valid JSON-like syntax
   (the file is a script: `window.tc100I18nXx = { ... };`).
2. Check your work (Python 3 only, no camera):

   ```sh
   python3 src/webui/i18n-strings.py --check --lang de     # structure, placeholders
   python3 src/webui/i18n-strings.py --missing --lang de   # English strings without a translation
   python3 src/webui/i18n-strings.py --unused --lang de    # entries that nothing uses any more
   ```

   `--missing` and `--unused` print `[code] string`; the regression tests fail on any output, so a new English
   sentence in a page needs its entry in **every** dictionary (or in `"untranslated"`). Without `--lang` all the
   dictionaries are checked.
3. Update the stamp: `sh src/webui/stamp-assets.sh` rewrites the `v` of the changed dictionary in `LANGS` (and the
   `?v=` of the pages). `sh src/webui/stamp-assets.sh --check` only reports a stale stamp.
4. Open a pull request against **`main`** (translations are not tied to the `DEV` kernel work). Say which language
   and, if you can, whether you are a native speaker. To see the result you can open the pages from `www/` served by
   any static web server (the CGI parts will be empty); `src/webui/screenshots/` shows how the project runs the pages
   against canned answers.

## Placeholders that must be kept

The check refuses a translation that loses one of these:

- `%s`, `%d` and other printf markers: same number, same kind (the order may change only if the language needs it and
  the text is not a printf with positional arguments; ask in the pull request).
- `{n}`, `{0}` and other braces: copy them unchanged.
- Numbers and units that appear in the English text.
- HTML (`<b>`, `<code>`, `&nbsp;`, links): keep the tags and attributes, translate only the text between them. Do not
  translate file names, keys of `boot.conf`, commands, URLs and product names (RTSP, ONVIF, MQTT, Home Assistant,
  Telegram, `tc100-<version>-update.tar`).
- In a `"rules"` entry every `$n` of the replacement must be a capture group of the regex, and every group must be
  used; the regexes must compile.

Ellipsis (`…`), colons and capitalisation follow the target language's own typography (French puts a space before `:`
`;` `?` `!`).

## Register and terminology (as found in the dictionaries)

| Language | Address form | Notes |
|---|---|---|
| fr | vouvoiement (*vous*, *votre*) | camera = *caméra*; typographic apostrophe in long texts, space before `:` |
| es | *usted* (*deje*, *elija*) | camera = *cámara* |
| de | *Sie* (*Ihre*) | nouns capitalised, compounds without spaces |
| pt (pt-BR) | Brazilian forms, neutral imperative | *câmera*, *arquivo*, *baixar* (not *câmara*, *ficheiro*, *descarregar*) |
| zh (zh-CN) | no honorific (neutral, no *您*) | Simplified characters, full-width punctuation (`，`、`：`), a space between Chinese and Latin words or numbers (`GitHub 上的最新版本`) |

Keep a term the same everywhere (the dictionaries are the glossary: search the file for *Wi-Fi*, *update*, *snapshot*
before inventing a new word).

## Adding a new language

1. Copy `www/i18n/fr.js` to `www/i18n/<code>.js` (two letters, `ll`; the file defines `window.tc100I18n` followed by
   the code with a capital first letter, like `tc100I18nFr`), then translate every value, the `"rules"` and keep
   `"untranslated"` consistent. Keys must be the same as in `fr.js`: `--check` compares them.
2. Add the language to `LANGS` in `www/scripts/i18n.js`: `{ code: "xx", name: "Native name", v: "<stamp>" }`, then run
   `sh src/webui/stamp-assets.sh` to set the stamp.
3. Run the three `i18n-strings.py` checks above and the regression tests (`sh tests/docker/local-ci.sh tests`).
4. Mention the language in the README table and in `CHANGELOG.md`.

The dictionary is served as a plain, uncompressed script (see the comment at the top of each file); a right-to-left language would need layout work in the CSS first: open an issue before you start.
