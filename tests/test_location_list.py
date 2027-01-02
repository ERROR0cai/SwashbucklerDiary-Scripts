import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from location_list_changes import patch

MARKUP = '<LocationCardList @bind-ShowAdd="showAdd">\n</LocationCardList>'
CODE = '''private ILocationService LocationService { get; set; } = default!;
        async Task UpdateLocationsAsync()
        {
        }
'''

class LocationListTests(unittest.TestCase):
    def test_patch_and_repeat(self):
        for nl in ('\n', '\r\n'):
            markup, code = patch(MARKUP.replace('\n', nl), CODE.replace('\n', nl))
            self.assertIn('ItemsProvider="LoadLocationsAsync"', markup)
            self.assertIn('QueryVirtualizeListAsync(parameters, sortOptions)', code)
            self.assertIn('parameters.TotalItemCount', code)
            self.assertEqual((markup, code), patch(markup, code))
            if nl == '\r\n':
                self.assertNotIn('\n', code.replace('\r\n', ''))

    def test_existing_provider_preserved(self):
        markup = '<LocationCardList ItemsProvider="ExistingLoader">'
        self.assertEqual((markup, CODE), patch(markup, CODE))

    def test_unexpected_structure_rejected(self):
        with self.assertRaises(ValueError):
            patch('<OtherList>', CODE)
        with self.assertRaises(ValueError):
            patch(MARKUP, 'class Changed {}')

if __name__ == '__main__':
    unittest.main()
