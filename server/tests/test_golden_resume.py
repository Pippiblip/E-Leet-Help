import json

import pytest

from server.app import create_app
from server.tests.golden import run as golden


def _sample():
    return {
        "id": "sample-1",
        "slug": "example-problem",
        "category": "clean",
        "code": "def solve():\n    return 1\n",
        "human": {"checks": {}, "scores": {}, "rung_id": "linear", "concept_rank": 1},
    }


def test_golden_resume_reuses_matching_progress(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "LLM_MODEL": "test-model"})
    sample = _sample()
    rows = [{"sample_id": sample["id"], "run": 1}]
    output = tmp_path / "results.json"

    with app.app_context():
        output.write_text(json.dumps({
            "fingerprint": golden._fingerprint([sample]),
            "rows": rows,
        }), encoding="utf-8")
        monkeypatch.setattr(golden, "_run_one", lambda _sample: pytest.fail("completed row reran"))

        assert golden.run_golden([sample], output, 1, 0) == rows


def test_golden_resume_rejects_results_from_another_model(tmp_path):
    sample = _sample()
    output = tmp_path / "results.json"
    first_app = create_app({"TESTING": True, "LLM_MODEL": "first-model"})
    second_app = create_app({"TESTING": True, "LLM_MODEL": "second-model"})

    with first_app.app_context():
        fingerprint = golden._fingerprint([sample])
    output.write_text(json.dumps({
        "fingerprint": fingerprint,
        "rows": [{"sample_id": sample["id"], "run": 1}],
    }), encoding="utf-8")

    with second_app.app_context(), pytest.raises(ValueError, match="do not match current labels"):
        golden.run_golden([sample], output, 1, 0)
