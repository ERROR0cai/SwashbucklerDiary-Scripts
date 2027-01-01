import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from search_missing_changes import patch_markup

# Minimal structure of upstream's mobile toolbar and desktop navigation.
UPSTREAM = '''<MultiSizeDisplay>
    <MobileContent>
        <MToolbar Extended>
            <ExtensionContent>
                <MChipGroup Style="min-width:0;" ShowArrows="true">
                </MChipGroup>
            </ExtensionContent>
        </MToolbar>
    </MobileContent>
</MultiSizeDisplay>
<div class="page-layout">
    <nav class="page-layout__nav">
        <MCard>
            <div class="nav-card__actions pa-4" style="display: grid;grid-template-columns: 1fr;gap: 8px;">
                <CustomMButton OnClick="ClearFilter">Reset</CustomMButton>
                <CustomMButton OnClick="()=>showFilterCondition = true">Filter conditions</CustomMButton>
            </div>
        </MCard>
    </nav>
    <div class="page-layout__main"></div>
</div>
'''

LEGACY = '''<div class="px-4 py-2" data-search-missing-entry>
    <MButton Text="true" Color="primary" OnClick="OpenMissingAttributes">
        @I18n.T("Missing attributes")
    </MButton>
</div>
'''


class SearchMissingUiTests(unittest.TestCase):
    def test_both_layouts_and_idempotence(self):
        for nl in ('\n', '\r\n'):
            src = UPSTREAM.replace('\n', nl)
            result = patch_markup(src, nl)
            mobile = result.split('<ExtensionContent>')[1].split('</ExtensionContent>')[0]
            desktop = result.split('<div class="nav-card__actions')[1].split('</div>')[0]
            self.assertIn('OnClick="OpenMissingAttributes"', mobile)
            self.assertIn('OnClick="OpenMissingAttributes"', desktop)
            self.assertEqual(result.count('Value="showMissingAttributes"'), 1)
            self.assertEqual(patch_markup(result, nl), result)

    def test_legacy_entry_migration(self):
        result = patch_markup(UPSTREAM.replace('<div class="page-layout">', LEGACY + '<div class="page-layout">'), '\n')
        self.assertNotIn('data-search-missing-entry', result)
        self.assertEqual(result.count('OnClick="OpenMissingAttributes"'), 2)
        self.assertEqual(patch_markup(result, '\n'), result)

    def test_unknown_layout_fails(self):
        with self.assertRaises(ValueError):
            patch_markup(UPSTREAM.replace('nav-card__actions', 'unknown-actions'), '\n')
        with self.assertRaises(ValueError):
            patch_markup(UPSTREAM.replace('ExtensionContent', 'OtherContent'), '\n')


if __name__ == '__main__':
    unittest.main()
