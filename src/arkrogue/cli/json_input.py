"""JSON file arguments shared by CLI commands."""

from pathlib import Path
import json


def json_path(value):
    return Path(str(value).removeprefix("@"))


def module_argument(value, *, growth=False):
    if value is None:
        return None
    if value.lstrip().startswith("{"):
        selection = json.loads(value)
    elif (
        value.startswith("@")
        or value.lower().endswith(".json")
        or (growth and value != "0" and Path(value).is_file())
    ):
        selection = json.loads(json_path(value).read_bytes())
    elif growth:
        return json.loads(value)
    else:
        return value
    if (
        not isinstance(selection, dict)
        or not isinstance(selection.get("id"), str)
        or type(selection.get("level")) is not int
    ):
        raise ValueError("模组 JSON 需要字符串 id 和整数 level")
    return selection
