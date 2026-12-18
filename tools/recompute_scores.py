#!/usr/bin/env python3
"""Recompute every score of the #172 RFC-0002 records from the public trial records alone.

Reads trials/<job>.jsonl of Nhckdvrl/hle-diamond-step-ace-records (one line per trial, with the
verifier's or the regrade's decision) and prints, per phase, the attempt scores, score_mean,
score_std and pass@k, the same way the RFC files were written: reward x 100 per question, an
execution failure or unresolved grading failure counts 0 and stays in the 25-question denominator.
With --check <experiments dir> it compares the numbers with the summary.yaml files and exits 1 on
any difference. Standard library only.

    python3 recompute_scores.py <records checkout> [--check <benchmark checkout>/experiments/hle-diamond-reasoning-50]
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

PHASES = {
    "hle-diamond-reasoning-50-baseline-nhckdvrl-step-5-20261218/test": ["test-base-stock-1", "test-base-stock-2", "test-base-stock-3"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/train-1": ["train-ace-h1-v1"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/train-2": ["train-ace-final"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/test": ["test-ace-final-1", "test-ace-final-2", "test-ace-final-3"],
}


def reward(t):
    """The decision the records carry: the verifier's, else a successful regrade's; None if neither."""
    for key in ("verifier_grading", "regrade_grading"):
        g = t.get(key) or {}
        if g.get("status") == "graded" and t.get("run_status") == "completed":
            return g.get("reward")
    return None


def phase(records, jobs):
    per, passed = [], {}
    for job in jobs:
        rows = [json.loads(l) for l in (records / "trials" / f"{job}.jsonl").read_text().splitlines() if l.strip()]
        # A cell whose Agent never started (server not ready, no request) counts the first rerun that started.
        for rf in sorted((records / "trials").glob(f"{job}-rerun*.jsonl")):
            for x in (json.loads(l) for l in rf.read_text().splitlines() if l.strip()):
                for i, t in enumerate(rows):
                    if (t["task"] == x["task"] and t.get("run_status") == "server_failed" and not t.get("requests")
                            and not (x.get("run_status") == "server_failed" and not x.get("requests"))):
                        rows[i] = x
        if len(rows) != 25:
            raise SystemExit(f"{job}: {len(rows)} trials, expected 25")
        scores = []
        for t in rows:
            s = 100.0 * (reward(t) or 0)
            scores.append(s)
            passed[t["task"]] = passed.get(t["task"], False) or s > 0
        per.append(statistics.mean(scores))
    return {"attempts": [round(x, 2) for x in per], "score_mean": round(statistics.mean(per), 2),
            "score_std": round(statistics.stdev(per), 2) if len(per) > 1 else None,
            "pass@k": round(100 * sum(passed.values()) / len(passed), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records", type=Path)
    ap.add_argument("--check", type=Path)
    a = ap.parse_args()
    bad = 0
    for name, jobs in PHASES.items():
        r = phase(a.records, jobs)
        line = f"{name}: attempts {r['attempts']} mean {r['score_mean']} std {r['score_std']} pass@k {r['pass@k']}"
        if a.check:
            text = (a.check / name / "summary.yaml").read_text()
            got = {k.strip(): v.strip() for k, v in (l.split(":", 1) for l in text.splitlines() if ":" in l)}
            for k in ("score_mean", "score_std", "pass@k"):
                want = "null" if r[k] is None else r[k]
                have = got[k]
                same = (have == "null" and want == "null") or (have != "null" and want != "null" and abs(float(have) - float(want)) < 0.006)
                if not same:
                    bad += 1
                    line += f"  MISMATCH {k}: file {have} vs recomputed {want}"
        print(line)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
