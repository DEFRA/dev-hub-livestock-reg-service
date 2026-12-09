#!/usr/bin/env python3
"""Add [JsonNumberHandling(AllowReadingFromString)] to generated NSwag properties.

A property is targeted when its OpenAPI schema lists both a numeric type
("integer" or "number") and "string" in its "type" array. The script is
idempotent, so it can be re-run after every regeneration of Models.g.cs.
"""

import argparse
import json
import re
import sys
from pathlib import Path

NUMBER_TYPES = {"integer", "number"}
ATTRIBUTE = (
    "[System.Text.Json.Serialization.JsonNumberHandling("
    "System.Text.Json.Serialization.JsonNumberHandling.AllowReadingFromString)]"
)
DEFAULT_MODELS_DIR = Path("DevHubLivestockRegService/DevHub/Models")


def pascal_case(name: str) -> str:
    return name[:1].upper() + name[1:]


def find_targets(spec: dict) -> list[tuple[str, str]]:
    """Return (schema name, JSON property name) pairs that accept number and string."""
    targets = []
    for schema_name, schema in spec.get("components", {}).get("schemas", {}).items():
        for prop_name, prop in schema.get("properties", {}).items():
            types = prop.get("type")
            types = set(types) if isinstance(types, list) else {types}
            if "string" in types and types & NUMBER_TYPES:
                targets.append((schema_name, prop_name))
    return targets


def apply_attribute(lines: list[str], class_name: str, json_name: str) -> bool:
    """Insert the attribute above the property. Returns True if the file changed."""
    class_header = re.compile(rf"^\s*public partial class {re.escape(class_name)}\b")
    start = next((i for i, line in enumerate(lines) if class_header.match(line)), None)
    if start is None:
        raise LookupError(f"class '{class_name}' not found in generated file")
    end = next((i for i in range(start + 1, len(lines)) if lines[i] == "    }"), None)
    if end is None:
        raise LookupError(f"could not find end of class '{class_name}'")

    json_attr = f'[System.Text.Json.Serialization.JsonPropertyName("{json_name}")]'
    json_index = next((i for i in range(start, end) if lines[i].strip() == json_attr), None)
    if json_index is None:
        raise LookupError(f"property '{json_name}' not found in class '{class_name}'")

    prop_index = next(i for i in range(json_index + 1, end) if lines[i].lstrip().startswith("public "))
    if any(lines[i].strip() == ATTRIBUTE for i in range(json_index, prop_index)):
        return False

    indent = lines[prop_index][: len(lines[prop_index]) - len(lines[prop_index].lstrip())]
    lines.insert(prop_index, indent + ATTRIBUTE)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec", type=Path, default=DEFAULT_MODELS_DIR / "Api.json",
                        help="OpenAPI spec used to generate the models (default: %(default)s)")
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS_DIR / "Generated" / "Models.g.cs",
                        help="Generated model file to patch (default: %(default)s)")
    args = parser.parse_args()

    if not args.spec.is_file():
        print(f"error: spec not found at {args.spec}", file=sys.stderr)
        return 1
    if not args.models.is_file():
        print(f"error: models file not found at {args.models}", file=sys.stderr)
        return 1

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    targets = find_targets(spec)
    if not targets:
        print("No number+string properties found in spec; nothing to do.")
        return 0

    original = args.models.read_text(encoding="utf-8")
    lines = original.split("\n")
    try:
        for schema_name, json_name in targets:
            changed = apply_attribute(lines, schema_name, json_name)
            status = "added" if changed else "already present"
            print(f"{schema_name}.{pascal_case(json_name)}: attribute {status}")
    except LookupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    updated = "\n".join(lines)
    if updated != original:
        with open(args.models, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
        print(f"Updated {args.models}")
    else:
        print("No changes required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
