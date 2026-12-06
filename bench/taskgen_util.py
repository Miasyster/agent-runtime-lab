"""Shared helpers for the task generators."""
from __future__ import annotations

from pathlib import Path

import yaml

OUT = Path(__file__).parent / "tasks"


class _Literal(str):
    pass


yaml.add_representer(_Literal, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|"))


def lit(obj):
    if isinstance(obj, str):
        return _Literal(obj) if "\n" in obj else obj
    if isinstance(obj, dict):
        return {k: lit(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [lit(v) for v in obj]
    return obj


def write(task: dict) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / f"{task['id']}.yaml").write_text(yaml.dump(lit(task), sort_keys=False, allow_unicode=True, width=120))
