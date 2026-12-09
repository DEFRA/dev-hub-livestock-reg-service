import sys
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import add_json_number_handling as script  # noqa: E402

ATTRIBUTE = script.ATTRIBUTE


def make_spec(properties):
    return {"components": {"schemas": {"Model": {"properties": properties}}}}


def make_class(json_name="count", prop_name="Count"):
    return [
        "    public partial class Model",
        "    {",
        f'        [System.Text.Json.Serialization.JsonPropertyName("{json_name}")]',
        f"        public int {prop_name} {{ get; set; }} = default!;",
        "    }",
    ]


class FindTargetsTests(unittest.TestCase):
    def test_integer_or_number_combined_with_string_are_targets(self):
        spec = make_spec({
            "page": {"type": ["integer", "string"]},
            "duration": {"type": ["number", "string"]},
            "status": {"type": ["null", "integer", "string"]},
        })
        self.assertEqual(
            sorted(script.find_targets(spec)),
            [("Model", "duration"), ("Model", "page"), ("Model", "status")],
        )

    def test_single_types_are_not_targets(self):
        spec = make_spec({
            "name": {"type": "string"},
            "count": {"type": "integer"},
            "flags": {"type": ["boolean", "null"]},
        })
        self.assertEqual(script.find_targets(spec), [])


class ApplyAttributeTests(unittest.TestCase):
    def test_inserts_attribute_above_property_with_same_indent(self):
        lines = make_class()
        self.assertTrue(script.apply_attribute(lines, "Model", "count"))
        self.assertEqual(lines[3], "        " + ATTRIBUTE)
        self.assertTrue(lines[4].lstrip().startswith("public int Count"))

    def test_second_application_is_a_no_op(self):
        lines = make_class()
        script.apply_attribute(lines, "Model", "count")
        snapshot = list(lines)
        self.assertFalse(script.apply_attribute(lines, "Model", "count"))
        self.assertEqual(lines, snapshot)

    def test_missing_class_raises(self):
        with self.assertRaises(LookupError):
            script.apply_attribute(make_class(), "Other", "count")

    def test_missing_property_raises(self):
        with self.assertRaises(LookupError):
            script.apply_attribute(make_class(), "Model", "total")


if __name__ == "__main__":
    unittest.main()
