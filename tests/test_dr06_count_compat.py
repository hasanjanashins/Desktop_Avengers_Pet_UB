import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import main


class CountCompatibilityTests(unittest.TestCase):
    def test_list_pets_co_still_counts_pets(self):
        script = Path(main.__file__).resolve()
        with tempfile.TemporaryDirectory() as cwd:
            root = Path(cwd).resolve()
            env = os.environ.copy()
            env.update(
                HOME=str(root / "home"),
                XDG_STATE_HOME=str(root / "state"),
                XDG_CONFIG_HOME=str(root / "config"),
            )
            env.pop("DISPLAY", None)
            env.pop("WAYLAND_DISPLAY", None)

            result = subprocess.run(
                [sys.executable, "-B", str(script), "--list-pets", "--co"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f"{len(main.POKEMON)}\n")
            self.assertEqual(result.stderr, "")
            self.assertEqual(list(root.iterdir()), [])
