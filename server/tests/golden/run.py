from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from flask import current_app

from server.app import create_app
from server.schema import AnalyzeRequest
from server.scoring.pipeline import analyze
from server.tests.golden.metrics import cohen_kappa, run_stability, score_mae
from server.tests.metamorphic.mutations import (
    add_dead_return,
    rename_locals,
    trailing_comment,
    whitespace_only,
)


HERE = Path(__file__).parent
REQUIRED_CATEGORIES = {"brute", "acceptable", "clean", "interview_grade"}
CHECK_IDS = {
    "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8", "Q9", "Q10",
    "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8",
    "C1", "C2", "C3", "C4", "C5",
}


def read_labels(directory: Path) -> list[dict[str, Any]]:
    files = sorted(directory.glob("*.json"))
    samples = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        _validate_label(data, path.name)
        samples.append(data)
    slugs = {sample["slug"] for sample in samples}
    if len(slugs) != 10 or len(samples) != 40:
        raise ValueError("Gold set must contain 10 problems and 40 human-labeled solutions.")
    for slug in slugs:
        categories = {sample["category"] for sample in samples if sample["slug"] == slug}
        if categories != REQUIRED_CATEGORIES:
            raise ValueError(f"{slug} must have exactly the four required solution categories.")
    return samples


def _validate_label(data: Any, source: str) -> None:
    required = {"id", "slug", "lang", "title", "difficulty", "topic_tags", "code", "category", "human"}
    if not isinstance(data, dict) or set(data) != required:
        raise ValueError(f"{source} must contain exactly the gold sample fields.")
    if data["category"] not in REQUIRED_CATEGORIES:
        raise ValueError(f"{source} has an unsupported category.")
    if "model" in data or "prediction" in data:
        raise ValueError(f"{source} mixes human labels with model output.")
    human = data["human"]
    if not isinstance(human, dict) or set(human) != {
        "checks", "scores", "rung_id", "concept_rank", "labelled_before_model"
    }:
        raise ValueError(f"{source} has incomplete human labels.")
    if human["labelled_before_model"] is not True:
        raise ValueError(f"{source} must attest that labels predate model output.")
    if set(human["checks"]) != CHECK_IDS:
        raise ValueError(f"{source} must label every rubric check.")
    if set(human["scores"]) != {"quality", "readability", "concept"}:
        raise ValueError(f"{source} must label all three scores.")
    if any(value not in {"pass", "partial", "fail", "na"} for value in human["checks"].values()):
        raise ValueError(f"{source} contains an unsupported check label.")
    if any(type(value) is not int or not 0 <= value <= 10 for value in human["scores"].values()):
        raise ValueError(f"{source} contains an invalid score label.")
    if type(human["concept_rank"]) is not int:
        raise ValueError(f"{source} must provide an integer concept rank.")


def _request(sample: dict[str, Any]) -> AnalyzeRequest:
    return AnalyzeRequest.model_validate({
        "install_id": "3f2b8c1e-8d0a-4b6e-9a57-1c2d3e4f5a6b",
        "submission_id": str(abs(hash(sample["id"])) % 10**31),
        "slug": sample["slug"],
        "title": sample["title"],
        "difficulty": sample["difficulty"],
        "topic_tags": sample["topic_tags"],
        "lang": sample["lang"],
        "code": sample["code"],
        "verdict": {},
        "history": [],
        "keep_code": False,
    })


def _predicted_checks(response: dict[str, Any]) -> dict[str, str]:
    checks = {}
    for dimension in response["scores"].values():
        for finding in dimension["ledger"]:
            checks[finding["check"]] = "partial" if finding["points"] < finding["sev"] else "fail"
    return checks


def _run_one(sample: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    result, input_tokens, output_tokens = analyze(_request(sample), use_cache=False)
    return {
        "prediction": result,
        "predicted_checks": _predicted_checks(result),
        "latency_s": time.monotonic() - started,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


def _fingerprint(samples: list[dict[str, Any]]) -> str:
    from server.scoring.rubric import PROMPT_VERSION, RUBRIC_VERSION

    config = {
        "samples": sorted(samples, key=lambda sample: sample["id"]),
        "rubric_version": RUBRIC_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model": current_app.config["LLM_MODEL"],
        "base_url": current_app.config["LLM_BASE_URL"],
    }
    payload = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_progress(output_path: Path, fingerprint: str) -> dict[str, Any]:
    if not output_path.exists():
        return {"fingerprint": fingerprint, "rows": [], "metamorphic": {}}
    progress = json.loads(output_path.read_text(encoding="utf-8"))
    if not isinstance(progress, dict):
        raise ValueError(f"{output_path} must contain a JSON object.")
    if (progress.get("rows") or progress.get("metamorphic")) and progress.get("fingerprint") != fingerprint:
        raise ValueError(
            "Existing golden results do not match current labels, rubric, prompt, or model. "
            "Choose a new --output path."
        )
    stored_fingerprint = progress.get("fingerprint")
    if stored_fingerprint is not None and stored_fingerprint != fingerprint:
        raise ValueError(
            "Existing golden results do not match current labels, rubric, prompt, or model. "
            "Choose a new --output path."
        )
    progress["fingerprint"] = fingerprint
    progress.setdefault("rows", [])
    progress.setdefault("metamorphic", {})
    return progress


def run_golden(
    samples: list[dict[str, Any]],
    output_path: Path,
    runs: int,
    min_interval: float,
) -> list[dict[str, Any]]:
    fingerprint = _fingerprint(samples)
    completed = _load_progress(output_path, fingerprint)
    rows = completed.get("rows", [])
    finished = {(row["sample_id"], row["run"]) for row in rows}
    last_call = 0.0
    for sample in samples:
        for run in range(1, runs + 1):
            if (sample["id"], run) in finished:
                continue
            delay = min_interval - (time.monotonic() - last_call)
            if delay > 0:
                time.sleep(delay)
            result = _run_one(sample)
            last_call = time.monotonic()
            rows.append({
                "sample_id": sample["id"],
                "slug": sample["slug"],
                "category": sample["category"],
                "run": run,
                "human": sample["human"],
                **result,
            })
            _atomic_json(output_path, {**completed, "fingerprint": fingerprint, "rows": rows})
            completed["rows"] = rows
    return rows


def run_metamorphic(
    samples: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    output_path: Path,
    min_interval: float,
) -> dict[str, Any]:
    fingerprint = _fingerprint(samples)
    existing = _load_progress(output_path, fingerprint)
    results = existing.get("metamorphic", {})
    clean_samples = [sample for sample in samples if sample["category"] == "clean"]
    baseline = {row["sample_id"]: row for row in rows if row["run"] == 1}
    by_problem = {}
    for sample in samples:
        by_problem.setdefault(sample["slug"], {})[sample["category"]] = sample
    last_call = 0.0
    for sample in clean_samples:
        base = baseline[sample["id"]]["prediction"]
        variants = [
            ("M1", trailing_comment(sample["code"], sample["lang"])),
            ("M2", rename_locals(sample["code"], sample["lang"], verbose=False)),
            ("M3", rename_locals(sample["code"], sample["lang"], verbose=True)),
            ("M4", add_dead_return(sample["code"], sample["lang"])),
            ("M6", whitespace_only(sample["code"])),
        ]
        for case, code in variants:
            key = f"{sample['id']}:{case}"
            if key in results:
                continue
            if code is None:
                results[key] = {"passed": False, "reason": "mutation_not_applicable"}
                continue
            delay = min_interval - (time.monotonic() - last_call)
            if delay > 0:
                time.sleep(delay)
            mutant = {**sample, "id": key, "code": code}
            actual = _run_one(mutant)["prediction"]
            last_call = time.monotonic()
            results[key] = {"passed": _metamorphic_pass(case, base, actual)}
            _atomic_json(
                output_path,
                {**existing, "fingerprint": fingerprint, "rows": rows, "metamorphic": results},
            )
            existing["metamorphic"] = results

    for slug, categories in by_problem.items():
        clean = categories.get("clean")
        brute = categories.get("brute")
        if clean is None or brute is None:
            continue
        clean_prediction = baseline[clean["id"]]["prediction"]
        brute_prediction = baseline[brute["id"]]["prediction"]
        results[f"{slug}:M5"] = {
            "passed": brute_prediction["scores"]["concept"]["value"] <= 3,
            "clean_score": clean_prediction["scores"]["concept"]["value"],
            "brute_score": brute_prediction["scores"]["concept"]["value"],
        }
    _atomic_json(
        output_path,
        {**existing, "fingerprint": fingerprint, "rows": rows, "metamorphic": results},
    )
    return results


def _metamorphic_pass(case: str, baseline: dict[str, Any], mutated: dict[str, Any]) -> bool:
    baseline_scores = {
        dimension: baseline["scores"][dimension]["value"]
        for dimension in ("quality", "readability", "concept")
    }
    mutated_scores = {
        dimension: mutated["scores"][dimension]["value"]
        for dimension in ("quality", "readability", "concept")
    }
    if case == "M1" or case == "M6":
        return baseline_scores == mutated_scores and (
            baseline["complexity"]["time"],
            baseline["complexity"]["space"],
            baseline["complexity"]["label"],
        ) == (
            mutated["complexity"]["time"],
            mutated["complexity"]["space"],
            mutated["complexity"]["label"],
        )
    if case == "M2":
        return mutated_scores["readability"] < baseline_scores["readability"] and (
            mutated_scores["concept"] == baseline_scores["concept"]
        )
    if case == "M3":
        return mutated_scores["readability"] <= baseline_scores["readability"]
    if case == "M4":
        return mutated_scores["quality"] < baseline_scores["quality"] and all(
            mutated_scores[dimension] <= baseline_scores[dimension]
            for dimension in ("readability", "concept")
        )
    return False


def evaluate_metrics(rows: list[dict[str, Any]], runs: int) -> dict[str, Any]:
    first_runs = {}
    for row in rows:
        if row["run"] == 1:
            first_runs[row["sample_id"]] = row
    per_check = {}
    for identifier in sorted(CHECK_IDS):
        human = [row["human"]["checks"][identifier] for row in first_runs.values()]
        model = [row["predicted_checks"].get(identifier, "pass") for row in first_runs.values()]
        per_check[identifier] = cohen_kappa(human, model)
    rung_matches = sum(
        row["prediction"]["complexity"]["rung"] == row["human"]["rung_id"]
        for row in first_runs.values()
    )
    rung_total = len(first_runs)
    mae = score_mae(list(first_runs.values()))
    stability = run_stability(rows, runs)
    latencies = sorted(
        row["latency_s"] for row in rows
        if row["run"] > 1
    )
    token_counts = [
        (row["input_tokens"] or 0) + (row["output_tokens"] or 0)
        for row in first_runs.values()
    ]
    dropped = [
        row["prediction"]["validation"]["dropped_findings"]
        for row in first_runs.values()
    ]
    finding_count = sum(
        row["prediction"]["validation"]["finding_candidates"]
        for row in first_runs.values()
    )
    metrics = {
        "per_check_kappa": per_check,
        "score_mae": mae,
        "rung_match": rung_matches / rung_total if rung_total else 0,
        "stability": stability,
        "p50_latency_s": _percentile(latencies, 0.5),
        "mean_tokens": statistics.mean(token_counts) if token_counts else 0,
        "dropped_finding_rate": sum(dropped) / max(1, finding_count),
        "concept_ordering_inversions": _concept_inversions(list(first_runs.values())),
    }
    return metrics


def _concept_inversions(rows: list[dict[str, Any]]) -> int:
    inversions = 0
    by_problem: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_problem.setdefault(row["slug"], []).append(row)
    for solutions in by_problem.values():
        for index, first in enumerate(solutions):
            for second in solutions[index + 1:]:
                first_rank = first["human"]["concept_rank"]
                second_rank = second["human"]["concept_rank"]
                first_score = first["prediction"]["scores"]["concept"]["value"]
                second_score = second["prediction"]["scores"]["concept"]["value"]
                if (first_rank < second_rank and first_score < second_score) or (
                    first_rank > second_rank and first_score > second_score
                ):
                    inversions += 1
    return inversions


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0
    return values[min(len(values) - 1, int((len(values) - 1) * percentile))]


def _atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def gates(metrics: dict[str, Any], metamorphic: dict[str, Any]) -> dict[str, Any]:
    kappa_failures = {
        check: value for check, value in metrics["per_check_kappa"].items()
        if value["unmeasurable"] or value["kappa"] is None or value["kappa"] < 0.6
    }
    return {
        "passed": not kappa_failures
        and metrics["score_mae"] <= 1
        and metrics["rung_match"] >= 0.9
        and metrics["concept_ordering_inversions"] == 0
        and metrics["stability"]["max_score_sd"] <= 0.3
        and metrics["stability"]["check_flip_rate"] <= 0.1
        and metrics["dropped_finding_rate"] <= 0.1
        and metrics["p50_latency_s"] < 8
        and metrics["mean_tokens"] <= 6000
        and bool(metamorphic)
        and all(result.get("passed") is True for result in metamorphic.values()),
        "unmeasurable_checks": [
            check for check, value in metrics["per_check_kappa"].items()
            if value["unmeasurable"]
        ],
        "metamorphic_passed": bool(metamorphic) and all(
            result.get("passed") is True for result in metamorphic.values()
        ),
        "kappa_failures": kappa_failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run human-labeled scoring gates; model calls require --live.")
    parser.add_argument("--labels-dir", type=Path, default=HERE / "labels")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--min-interval", type=float, default=1.0)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to enable provider calls. CI tests never call a live model.")
    if args.runs != 5:
        parser.error("The stability gate requires exactly five runs.")
    samples = read_labels(args.labels_dir)
    app = create_app({"TESTING": True, "RUBRIC_APPROVED": False, "SCORING_GATES_PASSED": False})
    with app.app_context():
        rows = run_golden(samples, args.output, args.runs, args.min_interval)
        metamorphic = run_metamorphic(samples, rows, args.output, args.min_interval)
    metrics = evaluate_metrics(rows, args.runs)
    gate_result = gates(metrics, metamorphic)
    report = {"metrics": metrics, "metamorphic": metamorphic, "gates": gate_result}
    _atomic_json(args.output.with_name("gate-report.json"), report)
    print(json.dumps(report, indent=2))
    return 0 if gate_result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
