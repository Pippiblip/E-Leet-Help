from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_DATA = json.loads(Path(__file__).with_name("rubric.json").read_text(encoding="utf-8"))
RUBRIC_VERSION = _DATA["version"]
CHECKS: list[dict[str, Any]] = _DATA["checks"]
STRENGTHS: dict[str, list[str]] = _DATA["strengths"]
STRENGTH_DEFINITIONS: dict[str, str] = _DATA["strength_definitions"]
EXCLUSIVE_PAIRS: list[list[str]] = _DATA["exclusive_pairs"]
CHECK_BY_ID = {check["id"]: check for check in CHECKS}
PROMPT_VERSION = "judge-v1"
