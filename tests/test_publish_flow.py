import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


class PublishFlowTests(unittest.TestCase):
    def run_flow(self, mode, updates, adopted=None):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(sys, 'argv', ['install.py']))
            for name, value in {
                'load_config': {}, 'configure': None, 'ask_project': Path('/project'),
                'ask_features': {'search_missing'}, 'ask_mode': mode,
                'state_path': Path('/state'), 'read_state': {}, 'prepare': {},
                'review_plan': [], 'show_summary': None, 'select_updates': updates,
                'adopt_matching_templates': adopted or {}, 'save_state': None,
                'apply_plan': None, 'preview': None, 'post_update': 7,
            }.items():
                mock = stack.enter_context(patch.object(install, name, return_value=value))
                if name == 'post_update':
                    publish = mock
                if name == 'apply_plan':
                    apply = mock
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            result = install.main()
            return result, publish.called, apply.called

    def test_no_changes_still_offers_publish(self):
        self.assertEqual(self.run_flow('2', []), (7, True, False))

    def test_adopted_state_still_offers_publish(self):
        self.assertEqual(self.run_flow('2', [], {'file': 'hash'}), (7, True, False))

    def test_preview_does_not_publish(self):
        self.assertEqual(self.run_flow('1', []), (0, False, False))

    def test_cancel_does_not_publish(self):
        self.assertEqual(self.run_flow('0', []), (0, False, False))
        self.assertEqual(self.run_flow('2', None), (0, False, False))

    def test_changes_still_apply_and_publish(self):
        self.assertEqual(self.run_flow('2', ['entry']), (7, True, True))


if __name__ == '__main__':
    unittest.main()
