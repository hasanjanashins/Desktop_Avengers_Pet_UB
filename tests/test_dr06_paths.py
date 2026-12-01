import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pet_config


class ConfigPathTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enter_fixture(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.enter_fixture(patch.dict(os.environ, {"HOME": str(self.home)}, clear=True))

    def enter_fixture(self, manager):
        value = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        return value

    def assert_path(self, platform, base):
        with patch.object(sys, "platform", platform):
            result = pet_config.default_config_path()
        self.assertIsInstance(result, str)
        self.assertEqual(result, os.path.join(base, "poke-deskbuddy", "config.json"))

    def test_linux_uses_absolute_xdg_without_creating_anything(self):
        xdg = self.root / "custom config"
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(xdg)):
            self.assert_path("linux", xdg)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_linux_falls_back_for_unset_or_empty_xdg(self):
        for value in (None, ""):
            with self.subTest(xdg=value), patch.dict(os.environ):
                if value is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = value
                self.assert_path("linux", self.home / ".config")

    def test_linux_ignores_relative_xdg(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME="relative/config"):
            self.assert_path("linux", self.home / ".config")

    def test_macos_ignores_absolute_xdg(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root / "xdg")):
            self.assert_path("darwin", self.home / "Library" / "Application Support")
