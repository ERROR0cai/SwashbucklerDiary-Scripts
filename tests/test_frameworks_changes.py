import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from frameworks_changes import adjust_target_frameworks
import install
from config_runtime import load_config

CURRENT = """<Project>
  <PropertyGroup>
    <TargetFrameworks>net10.0-android</TargetFrameworks>
    <TargetFrameworks Condition="!$([MSBuild]::IsOSPlatform('linux'))">$(TargetFrameworks);net10.0-ios;net10.0-maccatalyst</TargetFrameworks>
    <TargetFrameworks Condition="$([MSBuild]::IsOSPlatform('windows'))">$(TargetFrameworks);net10.0-windows10.0.19041.0</TargetFrameworks>
    <Nullable>enable</Nullable>
  </PropertyGroup>
</Project>
"""


class FrameworkChangesTests(unittest.TestCase):
    def test_current_and_repeat(self):
        for source in (CURRENT, CURRENT.replace('\n', '\r\n')):
            out = adjust_target_frameworks(source)
            self.assertEqual(out, source.replace(
                "!$([MSBuild]::IsOSPlatform('linux'))", "$([MSBuild]::IsOSPlatform('OSX'))"))
            self.assertEqual(adjust_target_frameworks(out), out)

    def test_legacy(self):
        old = CURRENT.replace(
            '<TargetFrameworks>net10.0-android</TargetFrameworks>\n'
            '    <TargetFrameworks Condition="!$([MSBuild]::IsOSPlatform(\'linux\'))">$(TargetFrameworks);net10.0-ios;net10.0-maccatalyst</TargetFrameworks>',
            '<TargetFrameworks>net10.0-android;net10.0-ios;net10.0-maccatalyst</TargetFrameworks>')
        out = adjust_target_frameworks(old)
        self.assertIn("IsOSPlatform('OSX')", out)
        self.assertEqual(adjust_target_frameworks(out), out)

    def test_already_restricted(self):
        for xml in (
            '<TargetFrameworks>net10.0-android;net10.0-windows10.0.19041.0</TargetFrameworks>',
            """<TargetFrameworks>net10.0-android</TargetFrameworks>
<TargetFrameworks Condition="$([MSBuild]::IsOSPlatform('windows'))">$(TargetFrameworks);net10.0-windows10.0.19041.0</TargetFrameworks>""",
        ):
            self.assertEqual(adjust_target_frameworks(xml), xml)

    def test_unknown_is_rejected(self):
        for xml in (CURRENT.replace('net10.0-ios;', 'net10.0-tizen;'),
                    CURRENT.replace("IsOSPlatform('linux')", "IsOSPlatform('freebsd')"),
                    CURRENT.replace('net10.0-android', '$(CustomFramework)')):
            with self.assertRaises(ValueError):
                adjust_target_frameworks(xml)

    def test_install_preserves_bom_and_repeat(self):
        package = Path(__file__).resolve().parents[1]
        config = load_config(package / 'config.json')
        install.configure(config)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file = root / config['paths']['maui_project']
            file.parent.mkdir(parents=True)
            file.write_bytes(b'\xef\xbb\xbf' + CURRENT.replace('\n', '\r\n').encode())
            plan = install.prepare(root, package, {'frameworks'})
            self.assertEqual(set(plan), {file})
            self.assertTrue(plan[file].startswith(b'\xef\xbb\xbf'))
            self.assertIn(b'\r\n', plan[file])
            file.write_bytes(plan[file])
            self.assertEqual(install.prepare(root, package, {'frameworks'}), {})


if __name__ == '__main__':
    unittest.main()
