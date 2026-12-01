import json
import tempfile
import unittest
from pathlib import Path

from pet_config import load_config


class PetConfigLoadingTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.directory = Path(temp_dir.name)
        self.path = self.directory / "pet.json"
        self.values = {
            "animation_speed": 2,
            "movement_speed": 3,
            "roaming_enabled": False,
            "reduced_motion": True,
            "interaction_enabled": False,
        }

    def test_loads_valid_json_from_path_and_str_with_fresh_normalized_results(self):
        self.path.write_text(json.dumps(self.values), encoding="utf-8")
        expected = dict(self.values, animation_speed=2.0, movement_speed=3.0)

        from_path = load_config(self.path)
        from_str = load_config(str(self.path))

        self.assertIsNot(from_path, from_str)
        for result in (from_path, from_str):
            self.assertEqual(result, expected)
            self.assertIs(type(result["animation_speed"]), float)
            self.assertIs(type(result["movement_speed"]), float)

    def test_missing_file_returns_defaults_without_creating_anything(self):
        expected = {
            "animation_speed": 1.0,
            "movement_speed": 1.0,
            "roaming_enabled": True,
            "reduced_motion": False,
            "interaction_enabled": True,
        }
        for path in (self.path, self.directory / "absent" / "pet.json"):
            with self.subTest(path=path):
                result = load_config(path)
                self.assertEqual(result, expected)
                for field, value in expected.items():
                    self.assertIs(type(result[field]), type(value))
                self.assertEqual(list(self.directory.iterdir()), [])

    def test_rejects_malformed_json_and_trailing_content(self):
        for text in ('{"animation_speed":', json.dumps(self.values) + "\n{}"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(self.path)

    def test_rejects_invalid_utf8(self):
        self.path.write_bytes(json.dumps(self.values).encode("utf-8") + b"\xff")
        with self.assertRaises(ValueError):
            load_config(self.path)

    def test_rejects_nonobjects_and_wrong_key_sets(self):
        missing = self.values.copy()
        del missing["roaming_enabled"]
        unknown = dict(self.values, unexpected=True)
        for values in (None, True, 1, "config", [], list(self.values.items()), missing, unknown):
            with self.subTest(values=values):
                self.path.write_text(json.dumps(values), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(self.path)

    def test_rejects_invalid_field_values_and_nonfinite_constants(self):
        invalid = (
            ("animation_speed", True),
            ("animation_speed", "2"),
            ("movement_speed", 0),
            ("movement_speed", -1),
            ("animation_speed", float("nan")),
            ("movement_speed", float("inf")),
            ("movement_speed", float("-inf")),
            ("roaming_enabled", 1),
            ("reduced_motion", "true"),
            ("interaction_enabled", None),
        )
        for field, value in invalid:
            with self.subTest(field=field, value=value):
                text = json.dumps(dict(self.values, **{field: value}), allow_nan=True)
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(self.path)

    def test_rejects_duplicate_key_with_otherwise_valid_values(self):
        text = json.dumps(self.values)[:-1] + ', "animation_speed": 2}'
        self.path.write_text(text, encoding="utf-8")
        with self.assertRaises(ValueError):
            load_config(self.path)

    def test_directory_path_raises_os_error_instead_of_returning_defaults(self):
        with self.assertRaises(OSError) as caught:
            load_config(self.directory)
        self.assertNotIsInstance(caught.exception, FileNotFoundError)
