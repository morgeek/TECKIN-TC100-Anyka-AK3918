"""3.5.1: Settings, Essential / Show all: what a new camera needs stays visible, everything else is only hidden."""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOID = {'input', 'img', 'br', 'hr', 'link', 'meta', 'source', 'col', 'wbr'}


class Cards(HTMLParser):
    def __init__(self):
        super().__init__(); self.stack = []; self.cards = {}; self.tabs = {}; self.title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'a' and 'data-tab' in a: self.tabs[a['data-tab']] = 'data-more' in a
        if tag in VOID: return
        self.stack.append((tag, 'data-more' in a, a.get('id')))
        if 'card-header-title' in (a.get('class') or ''): self.title = True

    def handle_endtag(self, tag):
        while self.stack and self.stack.pop()[0] != tag: pass

    def handle_data(self, d):
        if self.title: self.cards[d.strip()] = any(m for _, m, _ in self.stack); self.title = False


class Mode(unittest.TestCase):
    def setUp(self):
        self.s = (ROOT / 'www/settings.html').read_text(encoding='utf-8')
        self.p = Cards(); self.p.feed(self.s[:self.s.index('EliteUI.initDashboard')].rsplit('<script>', 1)[0])

    def test_essential_has_what_a_new_camera_needs(self):
        for t in ('Live image tuning', 'Motion and sound detection', 'Local backup recording', 'Alerts to your phone or server',
                  'Wi-Fi network', 'Time zone and clock', 'Password', 'Firmware update', 'Day/night mode', 'Stream addresses',
                  'Export and import settings'):
            self.assertIs(self.p.cards.get(t), False, t)
        for t in ('tab-image', 'tab-detect', 'tab-record', 'tab-notify', 'tab-network', 'tab-security', 'tab-backup'):
            self.assertIs(self.p.tabs.get(t), False, t)

    def test_a_hidden_section_has_only_hidden_cards_and_a_shown_one_is_not_empty(self):
        shown = [t for t, m in self.p.cards.items() if not m]
        self.assertLess(len(shown), len(self.p.cards) / 2)
        for t, more in self.p.tabs.items():
            self.assertEqual(bool(re.search(r'<div data-more class="tab-content[^"]*" id="%s"' % t, self.s)), more, t)

    def test_show_all_at_first_search_and_links_reach_everything(self):
        self.assertIn('data-mode="all" aria-pressed="true"', self.s)
        self.assertNotIn('class="is-simple"', self.s)
        self.assertIn('is-simple:not(.is-searching) [data-more]', (ROOT / 'www/css/ui.css').read_text(encoding='utf-8'))
        self.assertEqual(self.s.count('revealSetting('), 3)       # definition, section, field


if __name__ == '__main__':
    unittest.main()
