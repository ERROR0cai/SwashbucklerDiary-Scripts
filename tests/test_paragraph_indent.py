import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paragraph_indent_changes import patch_css, patch_utility

CSS = """.first-line-indent .vditor-reset > p,
.first-line-indent.vditor-reset > p {
    text-indent: 2rem;
}

    .first-line-indent .vditor-reset > p:has(img),
    .first-line-indent.vditor-reset > p:has(img) {
        text-indent: initial;
    }
"""

class ParagraphIndentTests(unittest.TestCase):
    def test_css_and_repeat(self):
        for nl in ('\n', '\r\n'):
            result = patch_css(CSS.replace('\n', nl))
            self.assertIn('text-indent: 2rem', result)
            self.assertIn('p.swd-image-start', result)
            self.assertNotIn(':has(img)', result)
            self.assertEqual(result, patch_css(result))
            if nl == '\r\n':
                self.assertNotIn('\n', result.replace('\r\n', ''))

    def test_local_separate_rules_without_image_reset(self):
        css = ('.first-line-indent .vditor-reset > p {' + '\r\n'
               '    text-indent: 2rem;' + '\r\n}\r\n\r\n'
               '.first-line-indent.vditor-reset > p {' + '\r\n'
               '    text-indent: 2rem;' + '\r\n}\r\n')
        result = patch_css(css)
        self.assertIn('p.swd-image-start', result)
        self.assertEqual(result, patch_css(result))
        self.assertNotIn('\n', result.replace('\r\n', ''))

    def test_grouped_base_without_reset(self):
        css = ('.first-line-indent .vditor-reset > p,\n'
               '.first-line-indent.vditor-reset > p { text-indent: 2rem; }\n')
        self.assertEqual(patch_css(css), patch_css(patch_css(css)))

    def test_unknown_css(self):
        with self.assertRaises(ValueError):
            patch_css('p { color: red; }')

    def test_utility_repeat_and_update(self):
        helper = (Path(__file__).resolve().parents[1] / 'paragraph_indent.js').read_text()
        result = patch_utility('const a = 1;\r\n', helper)
        self.assertEqual(result, patch_utility(result, helper))
        self.assertIn('const a = 1;', result)
        with self.assertRaises(ValueError):
            patch_utility('// Swashbuckler paragraph indentation', helper)

if __name__ == '__main__':
    unittest.main()
