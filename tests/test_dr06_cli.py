import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import main
import pet_config


class ConfigCommandTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.script = Path(main.__file__).resolve()
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        old_cwd = os.getcwd()
        self.stack.callback(os.chdir, old_cwd)
        os.chdir(self.root)
        self.xdg = self.root / "xdg-config"
        self.stack.enter_context(patch.dict(os.environ, {
            "HOME": str(self.root / "home"),
            "XDG_CONFIG_HOME": str(self.xdg),
            "XDG_STATE_HOME": str(self.root / "xdg-state"),
        }, clear=True))
        self.linux = self.stack.enter_context(patch.object(main, "run_pet_window"))
        self.register = self.stack.enter_context(patch.object(main, "register_pid_file"))
        self.popen = self.stack.enter_context(patch.object(subprocess, "Popen"))
        bridge = ModuleType("mac_overlay")
        self.mac = bridge.run_mac_pet_window = Mock()
        self.stack.enter_context(patch.dict(sys.modules, {"mac_overlay": bridge}))
        for name, replacement in (("Popen", self.popen), ("run_mac_pet_window", self.mac)):
            if hasattr(main, name):
                self.stack.enter_context(patch.object(main, name, replacement))
        self.stop = self.stack.enter_context(patch.object(main, "stop_running_pets", return_value=2))
        self.assets = self.stack.enter_context(
            patch.object(main, "check_assets", side_effect=self.report_assets)
        )
        self.settings = {
            "animation_speed": 2, "movement_speed": 3, "roaming_enabled": False,
            "reduced_motion": True, "interaction_enabled": False,
        }
        self.normalized = dict(self.settings, animation_speed=2.0, movement_speed=3.0)
        self.fixture_paths = set()
        self.addCleanup(self.assert_no_unexpected_files)

    @staticmethod
    def report_assets(*, json_output=False):
        if json_output:
            print(json.dumps({"total": 13, "invalid": 0, "valid": 13, "errors": []}))
            return 0
        print("All 13 bundled assets are valid.")
        return 0

    def invoke(self, *args, platform="linux"):
        stdout, stderr = io.StringIO(), io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(patch.object(sys, "argv", [str(self.script), *args]))
            stack.enter_context(patch.object(sys, "platform", platform))
            stack.enter_context(redirect_stdout(stdout))
            stack.enter_context(redirect_stderr(stderr))
            status = main.main()
        return status, stdout.getvalue(), stderr.getvalue()

    def write_fixture(self, name, contents):
        path = self.root / name
        path.write_bytes(contents)
        self.fixture_paths.add(path)
        return path

    def assert_no_unexpected_files(self):
        self.assertEqual(set(self.root.rglob("*")), self.fixture_paths)

    def assert_normalized(self, settings):
        self.assertEqual(settings, self.normalized)
        self.assertIs(type(settings["animation_speed"]), float)
        self.assertIs(type(settings["movement_speed"]), float)

    def assert_no_launch(self):
        self.linux.assert_not_called()
        self.mac.assert_not_called()
        self.register.assert_not_called()
        self.popen.assert_not_called()

    def test_missing_linux_config_uses_fresh_defaults_without_creating_directories(self):
        for args in ((), (), ("--config", "uncreated/config.json")):
            status, _, stderr = self.invoke("pikachu", *args)
            self.assertEqual(status, 0, stderr)
        self.assertEqual(self.linux.call_count, 3)
        supplied = [call.kwargs["config"] for call in self.linux.call_args_list]
        for config in supplied:
            self.assertEqual(config, pet_config.default_config())
        self.assertEqual(len({id(config) for config in supplied}), 3)
        self.assertFalse(self.xdg.exists())
        self.assertFalse((self.root / "uncreated").exists())
        self.mac.assert_not_called()
        self.popen.assert_not_called()

    def test_relative_explicit_config_reaches_linux_from_foreign_working_directory(self):
        path = self.write_fixture("pet settings.json", json.dumps(self.settings).encode())
        status, _, stderr = self.invoke("psyduck", "--interactive", "--config", path.name)
        self.assertEqual(status, 0, stderr)
        self.linux.assert_called_once()
        args, kwargs = self.linux.call_args
        self.assertEqual(args[0], "psyduck")
        self.assertIs(kwargs["interactive"], True)
        self.assert_normalized(kwargs["config"])
        self.register.assert_called_once_with("psyduck")
        self.mac.assert_not_called()
        self.popen.assert_not_called()

    def test_darwin_dispatch_passes_settings_to_the_mac_backend(self):
        path = self.write_fixture("mac.json", json.dumps(self.settings).encode())
        status, _, stderr = self.invoke("snorlax", "--config", str(path), platform="darwin")
        self.assertEqual(status, 0, stderr)
        self.mac.assert_called_once()
        args, kwargs = self.mac.call_args
        self.assertEqual(args[0], "snorlax")
        self.assertIs(kwargs["interactive"], False)
        self.assert_normalized(kwargs["config"])
        self.register.assert_called_once_with("snorlax")
        self.linux.assert_not_called()
        self.popen.assert_not_called()

    def test_invalid_json_or_schema_fails_before_single_launch(self):
        for name, contents in (("bad-json.json", b"{"), ("bad-schema.json", b'{"roaming_enabled": false}')):
            with self.subTest(file=name):
                path = self.write_fixture(name, contents)
                status, stdout, stderr = self.invoke("pikachu", "--config", str(path))
                self.assertEqual(status, 1)
                self.assertIn(str(path), stdout + stderr)
                self.assert_no_launch()
                self.assertEqual(path.read_bytes(), contents)

    def test_all_forwards_absolute_config_and_interactive_to_each_child(self):
        contents = json.dumps(self.settings).encode()
        path = self.write_fixture("all pets.json", contents)
        (self.root / "nested").mkdir()
        self.fixture_paths.add(self.root / "nested")
        relative_path = os.path.join("nested", "..", path.name)
        status, _, stderr = self.invoke("--all", "--interactive", "--config", relative_path)
        self.assertEqual(status, 0, stderr)
        pets = []
        for invocation in self.popen.call_args_list:
            argv = invocation.args[0] if invocation.args else invocation.kwargs["args"]
            self.assertEqual(list(argv[:2]), [sys.executable, str(self.script)])
            flags = list(argv[2:])
            split = [i for i, flag in enumerate(flags) if flag == "--config"]
            equals = [i for i, flag in enumerate(flags) if flag.startswith("--config=")]
            self.assertEqual(len(split) + len(equals), 1, flags)
            if split:
                i = split[0]
                forwarded = flags[i + 1]
                del flags[i:i + 2]
            else:
                forwarded = flags.pop(equals[0]).split("=", 1)[1]
            self.assertEqual(forwarded, str(path))
            self.assertIn("--interactive", flags)
            flags.remove("--interactive")
            self.assertEqual(len(flags), 1)
            pets.append(flags[0])
        self.assertCountEqual(pets, main.POKEMON.keys())
        self.register.assert_not_called()
        self.linux.assert_not_called()
        self.mac.assert_not_called()
        self.assertEqual(path.read_bytes(), contents)

    def test_malformed_all_config_prevents_spawn_and_is_not_repaired(self):
        for name, contents in (("bad-all.json", b'{"animation_speed":'), ("bad-all-schema.json", b"{}")):
            with self.subTest(file=name):
                path = self.write_fixture(name, contents)
                status, stdout, stderr = self.invoke("--all", "--config", str(path))
                self.assertEqual(status, 1)
                self.assertIn(str(path), stdout + stderr)
                self.assert_no_launch()
                self.assertEqual(path.read_bytes(), contents)

    def test_headless_commands_ignore_explicit_malformed_config(self):
        contents = b"not JSON\n"
        path = self.write_fixture("ignored.json", contents)
        names = sorted(main.POKEMON)
        cases = (
            (("--list-pets",), "\n".join(names) + "\n"),
            (("--list-pets", "--json"), names),
            (("--list-pets", "--count"), str(len(names)) + "\n"),
            (("--check-assets",), "All 13 bundled assets are valid.\n"),
            (("--check-assets", "--json"), {"total": 13, "invalid": 0, "valid": 13, "errors": []}),
            (("--stop", "psyduck"), "Stopped 2 Poke-DeskBuddy instance(s) (psyduck).\n"),
        )
        # Observe the real loader's file access even if dispatch imported it by name.
        with patch.object(pet_config, "open", wraps=open, create=True) as config_open:
            for args, expected in cases:
                with self.subTest(args=args):
                    self.assets.reset_mock()
                    self.stop.reset_mock()
                    status, stdout, stderr = self.invoke(*args, "--config", str(path))
                    self.assertEqual(status, 0, stderr)
                    self.assertEqual(stderr, "")
                    self.assertEqual(json.loads(stdout) if "--json" in args else stdout, expected)
                    if args[0] == "--check-assets":
                        self.assets.assert_called_once_with(json_output="--json" in args)
                    else:
                        self.assets.assert_not_called()
                    if args[0] == "--stop":
                        self.stop.assert_called_once_with("psyduck")
                    else:
                        self.stop.assert_not_called()
                    self.assert_no_launch()
                    self.assertEqual(path.read_bytes(), contents)
            config_open.assert_not_called()
