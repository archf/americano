import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile


KANATA = Path(__file__).resolve().parents[1]


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kanata-test-")
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)

    def run_script(self, name, *args, env=None):
        return subprocess.run(
            ["bash", str(KANATA / name), *map(str, args)],
            env=env,
            text=True,
            capture_output=True,
        )

    def run_make(self, target, *args, env=None, directory=KANATA):
        return subprocess.run(
            [
                "make",
                "--no-print-directory",
                "-C",
                str(directory),
                target,
                f"HOME={self.work}",
                f"KANATA_CONFIG_HOME={self.work / 'config' / 'kanata'}",
                *map(str, args),
            ],
            env=env,
            text=True,
            capture_output=True,
        )

    def test_link_and_repeat_preserve_existing_config(self):
        source = KANATA
        destination = self.work / "config" / "kanata"
        destination.mkdir(parents=True)
        (destination / "mine").write_text("keep")
        for _ in range(2):
            result = self.run_make("config")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(destination.readlink(), source)
        self.assertEqual(
            (destination.with_name("kanata.bak") / "mine").read_text(), "keep"
        )

    def test_existing_backup_is_not_overwritten(self):
        destination = self.work / "kanata"
        destination.write_text("current")
        backup = self.work / "kanata.bak"
        backup.write_text("backup")
        result = self.run_make("config", f"KANATA_CONFIG_HOME={destination}")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(destination.read_text(), "current")
        self.assertEqual(backup.read_text(), "backup")

    def test_broken_symlink_is_backed_up(self):
        destination = self.work / "kanata"
        destination.symlink_to(self.work / "missing")
        result = self.run_make("config", f"KANATA_CONFIG_HOME={destination}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / "kanata.bak").readlink(), self.work / "missing")

    def installer_env(self, system, arch, corrupt=False, missing_checksum=False):
        tools = self.work / "tools"
        tools.mkdir(exist_ok=True)
        fixtures = self.work / "fixtures"
        fixtures.mkdir(exist_ok=True)
        platform = "macos" if system == "Darwin" else "linux"
        cpu = "x64" if arch == "x86_64" else "arm64"
        asset = f"{platform}-binaries-{cpu}.zip"
        with zipfile.ZipFile(fixtures / asset, "w") as archive:
            archive.writestr(
                f"kanata_{platform}_{cpu}", "#!/bin/sh\nprintf 'kanata 1.12.0\\n'\n"
            )
        checksum = hashlib.sha256((fixtures / asset).read_bytes()).hexdigest()
        if corrupt:
            checksum = "0" * 64
        (fixtures / "sha256sums").write_text(
            "" if missing_checksum else f"{checksum}  {asset}\n"
        )
        scripts = {
            "uname": '#!/bin/sh\n[ "$1" = -m ] && echo "$TEST_ARCH"\n',
            "gh": """#!/bin/sh
printf '%s\n' "$@" >> "$TEST_GH_LOG"
[ "${TEST_MISSING_ASSET:-0}" = 1 ] && { echo 'no assets match the pattern' >&2; exit 1; }
while [ "$#" -gt 0 ]; do
  if [ "$1" = --dir ]; then shift; dir=$1; fi
  shift
done
cp "$TEST_FIXTURES"/* "$dir"/
""",
            "sudo": '#!/bin/sh\nprintf "Unexpected sudo\\n" >&2; exit 90\n',
        }
        for name, script in scripts.items():
            path = tools / name
            path.write_text(script)
            path.chmod(0o755)
        return {
            **os.environ,
            "PATH": str(tools) + os.pathsep + os.environ["PATH"],
            "TEST_ARCH": arch,
            "TEST_FIXTURES": str(fixtures),
            "TEST_GH_LOG": str(self.work / "gh.log"),
            "TMPDIR": str(self.work),
        }, asset

    def test_release_selection_and_idempotence(self):
        for system, arch in [
            ("Darwin", "arm64"),
            ("Darwin", "x86_64"),
            ("Linux", "x86_64"),
        ]:
            with self.subTest(system=system, arch=arch):
                env, asset = self.installer_env(system, arch)
                destination = self.work / f"installed {system}-{arch}"
                platform = "macos" if system == "Darwin" else "linux"
                result = self.run_script(
                    "install.sh", "v1.12.0", destination, platform, env=env
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                log = (self.work / "gh.log").read_text()
                self.assertIn(asset, log)
                self.assertTrue(os.access(destination, os.X_OK))
                again = self.run_script(
                    "install.sh", "v1.12.0", destination, platform, env=env
                )
                self.assertEqual(again.returncode, 0, again.stderr)
                self.assertEqual((self.work / "gh.log").read_text(), log)

    def test_bad_checksum_does_not_install(self):
        for missing in [False, True]:
            with self.subTest(missing=missing):
                env, _ = self.installer_env(
                    "Darwin", "arm64", corrupt=True, missing_checksum=missing
                )
                destination = self.work / "installed"
                destination.write_text("preserve")
                result = self.run_script(
                    "install.sh", "v1.12.0", destination, "macos", env=env
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(destination.read_text(), "preserve")

    def test_asset_availability_is_decided_by_github(self):
        env, _ = self.installer_env("Linux", "aarch64")
        env["TEST_MISSING_ASSET"] = "1"
        result = self.run_script(
            "install.sh", "v1.12.0", self.work / "installed", "linux", env=env
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no assets match", result.stderr)
        self.assertIn("linux-binaries-arm64.zip", (self.work / "gh.log").read_text())

    def test_new_user_install_directory_needs_no_sudo(self):
        env, _ = self.installer_env("Linux", "x86_64")
        destination = self.work / "new bin" / "kanata"
        result = self.run_script("install.sh", "v1.12.0", destination, "linux", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.access(destination, os.X_OK))

    def mock_tools(self, scripts, **variables):
        tools = self.work / "tools"
        tools.mkdir(exist_ok=True)
        for name, script in scripts.items():
            path = tools / name
            path.write_text("#!/bin/sh\nset -eu\n" + script)
            path.chmod(0o755)
        return {
            **os.environ,
            "PATH": str(tools) + os.pathsep + os.environ["PATH"],
            "TMPDIR": str(self.work),
            "TEST_LOG": str(self.work / "commands.log"),
            **variables,
        }

    def test_driver_package_and_active_extension_versions(self):
        env = self.mock_tools(
            {
                "plutil": """case "$6" in
  *SystemExtensions*) echo '1.8.0';;
  *Manager*) echo "$TEST_MANAGER_VERSION";;
  *) echo "$TEST_DAEMON_VERSION";;
esac
""",
                "systemextensionsctl": """printf '*\t*\tTEAM\torg.pqrs.Karabiner-DriverKit-VirtualHIDDevice (%s/1.8.0) VirtualHIDDevice [%s]\n' "$TEST_ACTIVE_VERSION" "$TEST_ACTIVE_STATE"
""",
            },
            TEST_MANAGER_VERSION="6.2.0",
            TEST_DAEMON_VERSION="6.2.0",
            TEST_ACTIVE_VERSION="1.8.0",
            TEST_ACTIVE_STATE="activated enabled",
        )
        result = self.run_script("check-driver.sh", "v6.2.0", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        for variable, value in [
            ("TEST_MANAGER_VERSION", "6.3.0"),
            ("TEST_DAEMON_VERSION", "6.1.0"),
            ("TEST_ACTIVE_VERSION", "1.7.0"),
            ("TEST_ACTIVE_STATE", "waiting for user"),
        ]:
            with self.subTest(variable=variable):
                result = self.run_script(
                    "check-driver.sh", "6.2.0", env={**env, variable: value}
                )
                self.assertNotEqual(result.returncode, 0)
        result = self.run_script("check-driver.sh", "6.3.0", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires v6.3.0", result.stderr)

    def test_missing_driver_fails_clearly(self):
        env = self.mock_tools({"plutil": "exit 1\n"})
        result = self.run_script("check-driver.sh", "6.2.0", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cannot read VirtualHIDDevice version", result.stderr)

    def test_permissions_are_scoped_and_idempotent(self):
        env = self.mock_tools(
            {
                "getent": 'exit "${TEST_GROUP_MISSING:-0}"\n',
                "sudo": """printf '%s\n' "$*" >> "$TEST_LOG"
if [ "$1" = tee ]; then cat >> "$TEST_LOG"; fi
""",
            }
        )
        for _ in range(2):
            result = self.run_make(
                "linux-permissions",
                "OSTYPE=linux-gnu",
                "KANATA_USER=tester",
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        log = (self.work / "commands.log").read_text()
        self.assertNotIn(
            "groupadd", log
        )  # Existing groups are never recreated/deleted.
        self.assertNotIn("chmod", log)
        self.assertIn("usermod -aG input,uinput tester", log)
        self.assertIn('MODE="0660", GROUP="uinput"', log)
        self.assertIn("tee /etc/modules-load.d/kanata.conf", log)
        self.assertIn("trigger --subsystem-match=misc --sysname-match=uinput", log)
        result = self.run_make(
            "linux-permissions",
            "OSTYPE=linux-gnu",
            "KANATA_USER=tester",
            env={**env, "TEST_GROUP_MISSING": "2"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "groupadd --system uinput", (self.work / "commands.log").read_text()
        )

    def test_service_install_copies_static_unit_without_backup_and_starts_it(self):
        env = self.mock_tools(
            {
                "kanata": 'printf "%s\\n" "$*" >> "$TEST_LOG"\n',
                "systemctl": 'printf "systemctl %s\\n" "$*" >> "$TEST_LOG"\n',
            }
        )
        directory = self.work / "units with spaces"
        unit = directory / "kanata.service"
        directory.mkdir()
        unit.write_text("old custom service")
        args = [
            "OSTYPE=linux-gnu",
            f"KANATA_SERVICE_DIR={directory}",
            "KANATA_BIN=missing-kanata",
            f"KANATA_INSTALL_DIR={self.work / 'custom bin'}",
        ]
        for _ in range(2):
            result = self.run_make("service", *args, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                unit.read_bytes(), (KANATA / "kanata.service").read_bytes()
            )
            self.assertEqual(unit.stat().st_mode & 0o777, 0o644)
            self.assertFalse(unit.with_suffix(".service.bak").exists())
        self.assertIn(
            'ExecStart=/usr/local/bin/kanata --no-wait --cfg "%E/kanata/linux.kbd"',
            unit.read_text(),
        )
        log = (self.work / "commands.log").read_text()
        self.assertEqual(
            log.splitlines(),
            [
                "systemctl --user daemon-reload",
                "systemctl --user enable --now kanata.service",
            ]
            * 2,
        )
        backup = unit.with_suffix(".service.bak")
        backup.write_text("keep old backup")
        unit.write_text("new custom service")
        result = self.run_make("service", *args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(unit.read_bytes(), (KANATA / "kanata.service").read_bytes())
        self.assertEqual(backup.read_text(), "keep old backup")

    def test_ostype_controls_platform_and_linux_run_is_unprivileged(self):
        env = self.mock_tools(
            {
                "kanata": 'printf "kanata %s\\n" "$*" >> "$TEST_LOG"\n',
                "sudo": 'echo "Unexpected sudo" >&2; exit 90\n',
            }
        )
        result = self.run_make("run", "OSTYPE=linux-gnu", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--no-wait --cfg", (self.work / "commands.log").read_text())
        for ostype, expected in [
            ("darwin25.0", "macos"),
            ("linux-gnu", "linux"),
            ("other", "linux"),
        ]:
            result = self.run_make("bin", "-n", f"OSTYPE={ostype}")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f'"{expected}"', result.stdout)
            self.assertEqual("check-driver.sh" in result.stdout, expected == "macos")

    def test_standalone_makefiles_work_with_f_from_another_directory(self):
        result = self.run_make("config", "-f", KANATA / "Makefile", directory=self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / "config" / "kanata").readlink(), KANATA)

    def test_install_uninstall_removes_binary_and_restores_config(self):
        env, _ = self.installer_env("Linux", "x86_64")
        env.update(
            self.mock_tools(
                {
                    "getent": "exit 0\n",
                    "sudo": 'printf "%s\\n" "$*" >> "$TEST_LOG"\nif [ "$1" = tee ]; then cat >/dev/null; fi\n',
                    "systemctl": 'echo "Unexpected systemctl during install" >&2; exit 90\n',
                }
            )
        )
        destination = self.work / "config" / "kanata"
        destination.mkdir(parents=True)
        (destination / "mine").write_text("keep")
        directory = self.work / "bin with spaces"
        args = [
            "OSTYPE=linux-gnu",
            f"KANATA_INSTALL_DIR={directory}",
            f"KANATA_SERVICE_DIR={self.work / 'units'}",
            "KANATA_USER=tester",
        ]
        result = self.run_make("install", *args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((directory / "kanata").is_file())
        self.assertEqual(destination.readlink(), KANATA)
        self.assertFalse((self.work / "units" / "kanata.service").exists())
        (self.work / "commands.log").write_text("")
        for _ in range(2):
            result = self.run_make("uninstall", *args, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((directory / "kanata").exists())
        self.assertEqual((destination / "mine").read_text(), "keep")
        self.assertEqual((self.work / "commands.log").read_text(), "")

    def test_uninstall_stops_service_and_leaves_old_unit_backup(self):
        env = self.mock_tools(
            {
                "kanata": 'printf "kanata 1.12.0\\n"\n',
                "systemctl": 'printf "systemctl %s\\n" "$*" >> "$TEST_LOG"\n',
            }
        )
        directory = self.work / "units with spaces"
        directory.mkdir()
        unit = directory / "kanata.service"
        unit.write_text("old custom unit")
        backup = unit.with_suffix(".service.bak")
        backup.write_text("keep old backup")
        args = [
            "OSTYPE=linux-gnu",
            f"KANATA_INSTALL_DIR={self.work / 'tools'}",
            f"KANATA_SERVICE_DIR={directory}",
        ]
        result = self.run_make("service", *args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        for _ in range(2):
            result = self.run_make("uninstall", *args, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.work / "tools" / "kanata").exists())
        self.assertFalse(unit.exists())
        self.assertEqual(backup.read_text(), "keep old backup")
        self.assertEqual(
            (self.work / "commands.log").read_text().splitlines(),
            [
                "systemctl --user daemon-reload",
                "systemctl --user enable --now kanata.service",
                "systemctl --user disable --now kanata.service",
                "systemctl --user daemon-reload",
            ],
        )

    def test_uninstall_removes_custom_unit_and_binary_without_inspecting_them(self):
        env = self.mock_tools(
            {
                "kanata": 'echo "Unexpected binary execution" >&2; exit 90\n',
                "systemctl": 'printf "systemctl %s\\n" "$*" >> "$TEST_LOG"\n',
            }
        )
        directory = self.work / "units"
        directory.mkdir()
        unit = directory / "kanata.service"
        unit.write_text("custom unit")
        result = self.run_make("config")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_make(
            "uninstall",
            "OSTYPE=linux-gnu",
            f"KANATA_INSTALL_DIR={self.work / 'tools'}",
            f"KANATA_SERVICE_DIR={directory}",
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.work / "tools" / "kanata").exists())
        self.assertFalse(unit.exists())
        self.assertFalse((self.work / "config" / "kanata").exists())

    def test_uninstall_removes_unrelated_binary_or_symlink_not_its_target(self):
        directory = self.work / "bin"
        directory.mkdir()
        binary = directory / "kanata"
        other = directory / "other"
        other.write_text("keep target")
        for kind in ["file", "symlink", "dangling symlink"]:
            with self.subTest(kind=kind):
                if kind == "file":
                    binary.write_text("another program")
                else:
                    binary.symlink_to(
                        other if kind == "symlink" else directory / "missing"
                    )
                result = self.run_make(
                    "uninstall", "OSTYPE=darwin25.0", f"KANATA_INSTALL_DIR={directory}"
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(binary.exists())
                self.assertFalse(binary.is_symlink())
                self.assertEqual(other.read_text(), "keep target")

    def test_uninstall_leaves_files_when_stopping_service_fails(self):
        env = self.mock_tools(
            {
                "kanata": 'printf "kanata 1.12.0\\n"\n',
                "systemctl": 'case "$*" in *disable*) exit 1;; esac\n',
            }
        )
        directory = self.work / "units"
        args = [
            "OSTYPE=linux-gnu",
            f"KANATA_INSTALL_DIR={self.work / 'tools'}",
            f"KANATA_SERVICE_DIR={directory}",
        ]
        result = self.run_make("service", *args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        original = (directory / "kanata.service").read_text()
        result = self.run_make("uninstall", *args, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((directory / "kanata.service").read_text(), original)
        self.assertTrue((self.work / "tools" / "kanata").exists())
        self.assertTrue((self.work / "config" / "kanata").is_symlink())

    def test_uninstall_uses_sudo_only_for_protected_binary_directory(self):
        env = self.mock_tools(
            {
                "kanata": 'printf "kanata 1.12.0\\n"\n',
                "sudo": 'printf "%s\\n" "$*" >> "$TEST_LOG"\nchmod u+w "$TEST_BIN_DIRECTORY"\n"$@"\n',
            },
            TEST_BIN_DIRECTORY=str(self.work / "tools"),
        )
        directory = self.work / "tools"
        directory.chmod(0o555)
        self.addCleanup(directory.chmod, 0o755)
        if os.access(directory, os.W_OK):
            self.skipTest("Current user can still write to the protected directory")
        result = self.run_make(
            "uninstall", "OSTYPE=darwin25.0", f"KANATA_INSTALL_DIR={directory}", env=env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((directory / "kanata").exists())
        self.assertEqual(
            (self.work / "commands.log").read_text().strip(),
            f"rm -f -- {directory / 'kanata'}",
        )
        result = self.run_make(
            "uninstall", "OSTYPE=darwin25.0", f"KANATA_INSTALL_DIR={directory}", env=env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len((self.work / "commands.log").read_text().splitlines()), 1)

    def test_uninstall_missing_files_does_not_call_sudo_or_systemctl(self):
        env = self.mock_tools(
            {
                "sudo": 'echo "Unexpected sudo" >&2; exit 90\n',
                "systemctl": 'echo "Unexpected systemctl" >&2; exit 90\n',
            }
        )
        for ostype in ["darwin25.0", "linux-gnu"]:
            with self.subTest(ostype=ostype):
                result = self.run_make(
                    "uninstall",
                    f"OSTYPE={ostype}",
                    f"KANATA_INSTALL_DIR={self.work / 'missing bin'}",
                    f"KANATA_SERVICE_DIR={self.work / 'missing units'}",
                    env=env,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_service_start_failure_fails_make(self):
        env = self.mock_tools(
            {
                "systemctl": 'printf "systemctl %s\\n" "$*" >> "$TEST_LOG"\ncase "$*" in *enable*) exit 1;; esac\n',
            }
        )
        result = self.run_make(
            "service",
            "OSTYPE=linux-gnu",
            f"KANATA_SERVICE_DIR={self.work / 'units'}",
            env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            (self.work / "commands.log").read_text().splitlines(),
            [
                "systemctl --user daemon-reload",
                "systemctl --user enable --now kanata.service",
            ],
        )
