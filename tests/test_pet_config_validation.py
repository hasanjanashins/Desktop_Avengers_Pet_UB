import unittest
from decimal import Decimal
from fractions import Fraction
from types import MappingProxyType

from pet_config import default_config, validate_config


class PetConfigValidationTests(unittest.TestCase):
    def setUp(self):
        self.values = {
            "animation_speed": 2,
            "movement_speed": 0.5,
            "roaming_enabled": False,
            "reduced_motion": True,
            "interaction_enabled": False,
        }
        self.speed_fields = ("animation_speed", "movement_speed")
        self.boolean_fields = (
            "roaming_enabled",
            "reduced_motion",
            "interaction_enabled",
        )

    def test_defaults_and_freshness(self):
        expected = {
            "animation_speed": 1.0,
            "movement_speed": 1.0,
            "roaming_enabled": True,
            "reduced_motion": False,
            "interaction_enabled": True,
        }
        first = default_config()
        second = default_config()
        self.assertEqual(first, expected)
        self.assertEqual(second, expected)
        for field, value in expected.items():
            self.assertIs(type(first[field]), type(value))
            self.assertIs(type(second[field]), type(value))
        self.assertIsNot(first, second)
        first["animation_speed"] = 9.0
        self.assertEqual(second, expected)
        self.assertEqual(default_config(), expected)

    def test_valid_values_normalize_without_mutating_input(self):
        for animation, movement in ((2, 0.5), (0.5, 2)):
            with self.subTest(animation=animation, movement=movement):
                values = dict(self.values, animation_speed=animation, movement_speed=movement)
                before = values.copy()
                expected = dict(before, animation_speed=float(animation), movement_speed=float(movement))

                normalized = validate_config(values)

                self.assertIsNot(normalized, values)
                self.assertEqual(normalized, expected)
                self.assertEqual(values, before)
                for field in before:
                    self.assertIs(type(values[field]), type(before[field]))
                    self.assertIs(type(normalized[field]), type(expected[field]))

    def test_rejects_non_dict_structures(self):
        for values in (None, 5, "config", list(self.values.items()), MappingProxyType(self.values)):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    validate_config(values)

    def test_rejects_missing_and_unknown_keys(self):
        for field in self.values:
            with self.subTest(missing=field):
                values = self.values.copy()
                del values[field]
                with self.assertRaises(ValueError):
                    validate_config(values)
        with self.assertRaises(ValueError):
            validate_config(dict(self.values, unexpected=True))
        renamed = self.values.copy()
        renamed["unknown_speed"] = renamed.pop("animation_speed")
        with self.assertRaises(ValueError):
            validate_config(renamed)

    def test_rejects_unsupported_speed_types(self):
        class IntSubclass(int):
            pass

        class FloatSubclass(float):
            pass

        invalid = (
            "2", None, [], {}, 2 + 0j, Decimal("2"), Fraction(2, 1),
            IntSubclass(2), FloatSubclass(2),
        )
        for field in self.speed_fields:
            for value in invalid:
                with self.subTest(field=field, value=value, value_type=type(value)):
                    with self.assertRaises(ValueError):
                        validate_config(dict(self.values, **{field: value}))

    def test_rejects_bool_for_both_speeds(self):
        for field in self.speed_fields:
            for value in (True, False):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_config(dict(self.values, **{field: value}))

    def test_rejects_zero_and_negative_speeds(self):
        for field in self.speed_fields:
            for value in (0, 0.0, -0.0, -1, -0.5):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_config(dict(self.values, **{field: value}))

    def test_rejects_nonfinite_speeds(self):
        for field in self.speed_fields:
            for value in (float("nan"), float("inf"), float("-inf")):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_config(dict(self.values, **{field: value}))

    def test_reports_integer_conversion_overflow_as_value_error(self):
        for field in self.speed_fields:
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    validate_config(dict(self.values, **{field: 10**400}))

    def test_rejects_nonbool_for_each_boolean_field(self):
        for field in self.boolean_fields:
            for value in (0, 1, 0.0, 1.0, "true", None):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_config(dict(self.values, **{field: value}))
