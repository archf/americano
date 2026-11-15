from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MakefileTests(unittest.TestCase):
    def test_root_exposes_only_component_install_and_uninstall(self):
        result = subprocess.run(
            ["make", "--no-print-directory", "-C", str(ROOT), "-np", "help"],
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        targets = set(
            re.findall(r"^(?:kanata|hammerspoon)[\w-]*:", result.stdout, re.MULTILINE)
        )
        self.assertEqual(
            targets,
            {
                "kanata-install:",
                "kanata-uninstall:",
                "hammerspoon-install:",
                "hammerspoon-uninstall:",
            },
        )

    def test_root_wrappers_dispatch_independently_and_forward_overrides(self):
        for component in ["kanata", "osx/hammerspoon"]:
            for action in ["install", "uninstall"]:
                with (
                    self.subTest(component=component, action=action),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    work = Path(directory)
                    shutil.copy2(ROOT / "Makefile", work / "Makefile")
                    child = work / component
                    child.mkdir(parents=True)
                    (child / "Makefile").write_text(
                        ".PHONY: install uninstall\ninstall uninstall:\n"
                        '\t@printf "%s\\n" "$(VALUE)" "$(CURDIR)" "$@" > "$(LOG)"\n'
                    )
                    log = work / "calls.log"
                    target = f"{Path(component).name}-{action}"
                    result = subprocess.run(
                        [
                            "make",
                            "--no-print-directory",
                            "-C",
                            str(work),
                            target,
                            "VALUE=forwarded value",
                            f"LOG={log}",
                        ],
                        text=True,
                        capture_output=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        log.read_text().splitlines(),
                        ["forwarded value", str(child.resolve()), action],
                    )

    def test_component_suites_work_without_root_makefile_or_other_components(self):
        for component in ["kanata", "osx/hammerspoon"]:
            with (
                self.subTest(component=component),
                tempfile.TemporaryDirectory() as directory,
            ):
                work = Path(directory)
                (work / "make").mkdir()
                shutil.copy2(ROOT / "make/common.mk", work / "make/common.mk")
                shutil.copytree(
                    ROOT / component,
                    work / component,
                    ignore=shutil.ignore_patterns("__pycache__", "Spoons"),
                )
                if component == "osx/hammerspoon":
                    # Default suite must not require the optional bridge or its tests.
                    (work / component / "kanata.lua").unlink()
                    (work / component / "tests/kanata.lua").unlink()
                env = dict(os.environ)
                env.pop("KANATA_SIMULATOR", None)
                result = subprocess.run(
                    [
                        "make",
                        "--no-print-directory",
                        "-C",
                        str(work / component),
                        "test",
                    ],
                    env=env,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
