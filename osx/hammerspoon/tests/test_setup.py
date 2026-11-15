from pathlib import Path
import subprocess
import tempfile
import unittest


HAMMERSPOON = Path(__file__).resolve().parents[1]


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hammerspoon-test-")
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)

    def run_make(self, target, *args, directory=HAMMERSPOON):
        return subprocess.run(
            [
                "make",
                "--no-print-directory",
                "-C",
                str(directory),
                target,
                f"HOME={self.work}",
                *map(str, args),
            ],
            text=True,
            capture_output=True,
        )

    def test_link_is_repeatable(self):
        for _ in range(2):
            result = self.run_make("install")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / ".hammerspoon").readlink(), HAMMERSPOON)

    def test_standalone_makefile_works_with_f_from_another_directory(self):
        result = self.run_make(
            "install", "-f", HAMMERSPOON / "Makefile", directory=self.work
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / ".hammerspoon").readlink(), HAMMERSPOON)

    def test_uninstall_restores_config_and_repeats(self):
        destination = self.work / ".hammerspoon"
        destination.mkdir()
        (destination / "mine.lua").write_text("keep")
        for target in ["install", "uninstall", "uninstall"]:
            result = self.run_make(target)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(destination.is_symlink())
        self.assertEqual((destination / "mine.lua").read_text(), "keep")
        self.assertFalse((self.work / ".hammerspoon.bak").exists())

    def test_uninstall_leaves_custom_configs_and_orphaned_backups(self):
        destination = self.work / ".hammerspoon"
        backup = self.work / ".hammerspoon.bak"
        destination.mkdir()
        backup.write_text("keep backup")
        result = self.run_make("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(destination.is_dir())
        self.assertEqual(backup.read_text(), "keep backup")
        destination.rmdir()
        destination.symlink_to(self.work / "missing")
        result = self.run_make("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(destination.readlink(), self.work / "missing")
        self.assertEqual(backup.read_text(), "keep backup")

    def test_uninstall_restores_dangling_backup(self):
        destination = self.work / ".hammerspoon"
        destination.symlink_to(self.work / "missing")
        for target in ["install", "uninstall"]:
            result = self.run_make(target)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(destination.readlink(), self.work / "missing")

    def test_existing_backup_is_not_overwritten(self):
        destination = self.work / ".hammerspoon"
        backup = self.work / ".hammerspoon.bak"
        destination.write_text("current")
        backup.write_text("backup")
        result = self.run_make("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(destination.read_text(), "current")
        self.assertEqual(backup.read_text(), "backup")

    def test_config_home_override(self):
        destination = self.work / "config with spaces"
        for target in ["install", "uninstall"]:
            result = self.run_make(target, f"HAMMERSPOON_CONFIG_HOME={destination}")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(destination.is_symlink(), target == "install")
