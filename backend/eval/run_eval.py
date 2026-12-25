"""Measures the AI risk summary on the fixed test set (eval/test_areas.json).

Usage (from the backend folder, with `npm run db` running):
    .venv\\Scripts\\python eval\\run_eval.py            # Gemini + validator + fallback, as in production
    .venv\\Scripts\\python eval\\run_eval.py --no-llm   # rule-based only (checks the pipeline without a key)

Writes eval/results.json (every case) and eval/results.md (the table for the slide);
--no-llm runs write eval/results-no-llm.* instead.
Analyses are not saved to ai_analyses, so evaluation runs do not distort the live fallback-rate metric.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE.parent.parent / ".env.local")
load_dotenv(HERE.parent / ".env", override=True)

from domain import BBox  # noqa: E402
from services.analysis_service import AnalysisService  # noqa: E402
from services.repository import PostgisHazardRepository  # noqa: E402
from services.summarizers import PROMPT_VERSION, GeminiSummarizer  # noqa: E402


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-llm", action="store_true", help="skip Gemini and test the rule-based path only")
    parser.add_argument("--pause", type=float, default=4.0, help="seconds between Gemini calls (free-tier rate limit)")
    args = parser.parse_args()

    areas = json.loads((HERE / "test_areas.json").read_text(encoding="utf-8"))["areas"]
    primary = None if args.no_llm else GeminiSummarizer()
    service = AnalysisService(PostgisHazardRepository(), primary)

    cases = []
    for i, area in enumerate(areas, 1):
        started = time.perf_counter()
        r = service.analyze_area(BBox(*area["bbox"]), save=False)
        total_ms = int((time.perf_counter() - started) * 1000)
        cases.append({
            "id": area["id"],
            "status": r.status,
            "risk_level": r.summary.risk_level.value,
            "baseline_risk_level": r.baseline_risk_level.value,
            "agrees_with_baseline": r.summary.risk_level == r.baseline_risk_level,
            "model_latency_ms": r.latency_ms,
            "total_latency_ms": total_ms,
            "validation_errors": r.validation_errors,
            "summary": r.summary.summary,
        })
        print(f"[{i:2}/{len(areas)}] {area['id']:<28} {r.status:<8} {r.summary.risk_level.value:<8} "
              f"(baseline {r.baseline_risk_level.value:<8}) {r.latency_ms:>6} ms  {'; '.join(r.validation_errors)[:90]}")
        if primary and i < len(areas):
            time.sleep(args.pause)

    n = len(cases)
    ok = [c for c in cases if c["status"] == "ok"]
    call_failures = [c for c in cases if any(e.startswith("model call failed") for e in c["validation_errors"])]
    answered = n - len(call_failures)  # replies that reached the validator
    latencies = [c["model_latency_ms"] / 1000 for c in cases if c not in call_failures] if primary else \
                [c["total_latency_ms"] / 1000 for c in cases]
    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "rule-based only" if args.no_llm else service.primary.name,
        "prompt_version": PROMPT_VERSION,
        "test_set_size": n,
        "passed_validation_pct": round(100 * len(ok) / answered, 1) if (primary and answered) else None,
        "model_call_failures": len(call_failures),
        "fallback_rate_pct": round(100 * (n - len(ok)) / n, 1),
        "agrees_with_baseline_pct": round(100 * sum(c["agrees_with_baseline"] for c in ok) / len(ok), 1) if ok else None,
        "latency_p50_s": round(statistics.median(latencies), 2) if latencies else None,
        "latency_p95_s": round(percentile(latencies, 0.95), 2) if latencies else None,
        "top_rejection_reasons": {},
    }
    for c in cases:
        for e in c["validation_errors"]:
            key = e.split(":")[0]
            summary["top_rejection_reasons"][key] = summary["top_rejection_reasons"].get(key, 0) + 1

    suffix = "-no-llm" if args.no_llm else ""
    (HERE / f"results{suffix}.json").write_text(json.dumps({"summary": summary, "cases": cases}, indent=1, ensure_ascii=False),
                                      encoding="utf-8")
    md = [
        f"# AI evaluation — {summary['mode']} (prompt {PROMPT_VERSION})",
        "",
        f"Run at {summary['run_at']} on {n} fixed test areas (`eval/test_areas.json`).",
        "",
        "| Metric | Result |",
        "| --- | --- |",
        f"| Replies that passed format + content checks | {summary['passed_validation_pct'] if summary['passed_validation_pct'] is not None else 'n/a'} % |",
        f"| Model calls that failed (timeout / error) | {summary['model_call_failures']} of {n} |",
        f"| Fallback rate (user saw the rule-based summary) | {summary['fallback_rate_pct']} % |",
        f"| Accepted replies whose risk level equals the rule baseline | {summary['agrees_with_baseline_pct'] if summary['agrees_with_baseline_pct'] is not None else 'n/a'} % |",
        f"| Latency p50 / p95 | {summary['latency_p50_s']} s / {summary['latency_p95_s']} s |",
        "",
        "Rejection reasons: " + (", ".join(f"{k} ({v})" for k, v in summary["top_rejection_reasons"].items()) or "none"),
    ]
    (HERE / f"results{suffix}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n" + "\n".join(md))


if __name__ == "__main__":
    main()
