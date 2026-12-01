import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pet_config import load_config, save_config


class PetConfigSavingTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.directory = Path(temp_dir.name)
        self.path = self.directory / "pet.json"
        self.values = {
            "animation_speed": 3,
            "movement_speed": 0.75,
            "roaming_enabled": False,
            "reduced_motion": True,
            "interaction_enabled": False,
        }
        self.expected = dict(self.values, animation_speed=3.0)
        self.original_bytes = b"original destination bytes\n\x00\xff"

    def assert_original_untouched(self):
        self.assertEqual(self.path.read_bytes(), self.original_bytes)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_round_trip_nondefault_values(self):
        save_config(self.path, self.values)

        result = load_config(str(self.path))
        self.assertEqual(result, self.expected)
        self.assertIs(type(result["animation_speed"]), float)
        self.assertIs(type(result["movement_speed"]), float)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_replaces_existing_destination_once_with_staged_json(self):
        self.path.write_bytes(self.original_bytes)
        real_replace = os.replace

        def observe_replace(src, dst, **kwargs):
            staged = Path(src)
            destination = Path(dst)
            self.assertEqual(destination.resolve(), self.path.resolve())
            self.assertEqual(destination.read_bytes(), self.original_bytes)
            self.assertEqual(staged.parent.resolve(), self.directory.resolve())
            self.assertFalse(staged.samefile(destination))
            staged_values = json.loads(staged.read_text(encoding="utf-8"))
            self.assertEqual(staged_values, self.expected)
            self.assertIs(type(staged_values["animation_speed"]), float)
            self.assertIs(type(staged_values["movement_speed"]), float)
            return real_replace(src, dst, **kwargs)

        with patch("pet_config.os.replace", side_effect=observe_replace) as replace:
            save_config(str(self.path), self.values)

        replace.assert_called_once()
        self.assertNotEqual(self.path.read_bytes(), self.original_bytes)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.expected)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_invalid_values_preserve_destination_without_creating_tempfile(self):
        self.path.write_bytes(self.original_bytes)
        values = dict(self.values, movement_speed=True)
        with patch("pet_config.tempfile.NamedTemporaryFile") as create_temp:
            with self.assertRaises(ValueError):
                save_config(self.path, values)

        create_temp.assert_not_called()
        self.assert_original_untouched()

    def test_missing_parent_raises_without_creating_directories(self):
        path = self.directory / "absent" / "pet.json"
        with self.assertRaises(FileNotFoundError):
            save_config(path, self.values)

        self.assertEqual(list(self.directory.iterdir()), [])

    def test_tempfile_creation_failure_preserves_destination(self):
        self.path.write_bytes(self.original_bytes)
        error = OSError("tempfile creation failed")
        with patch("pet_config.tempfile.NamedTemporaryFile", side_effect=error):
            with self.assertRaises(OSError) as caught:
                save_config(self.path, self.values)

        self.assertIs(caught.exception, error)
        self.assert_original_untouched()

    def test_partial_json_write_failure_cleans_up_and_preserves_destination(self):
        self.path.write_bytes(self.original_bytes)
        error = OSError("partial JSON write failed")

        def partial_dump(obj, fp, *args, **kwargs):
            fp.write('{"animation_speed":')
            raise error

        with patch("pet_config.json.dump", side_effect=partial_dump):
            with self.assertRaises(OSError) as caught:
                save_config(self.path, self.values)

        self.assertIs(caught.exception, error)
        self.assert_original_untouched()

    def test_fsync_failure_cleans_up_and_preserves_destination(self):
        self.path.write_bytes(self.original_bytes)
        error = OSError("fsync failed")
        with patch("pet_config.os.fsync", side_effect=error):
            with self.assertRaises(OSError) as caught:
                save_config(self.path, self.values)

        self.assertIs(caught.exception, error)
        self.assert_original_untouched()

    def test_replace_failure_cleans_up_and_preserves_destination(self):
        self.path.write_bytes(self.original_bytes)
        error = OSError("replace failed")
        with patch("pet_config.os.replace", side_effect=error) as replace:
            with self.assertRaises(OSError) as caught:
                save_config(self.path, self.values)

        replace.assert_called_once()
        self.assertIs(caught.exception, error)
        self.assert_original_untouched()
