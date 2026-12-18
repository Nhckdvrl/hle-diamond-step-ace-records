#!/usr/bin/env python3
"""Test-phase analysis of #172: Baseline (stock) vs the frozen ACE playbook, 3 paired attempts.

- scores per attempt (correct / 25 x 100), mean, sample SD, pass@3;
- paired cells (attempt k of both arms on the same question): better / worse / same, and
  per question the correct count out of 3 in each arm, with questions that went from wrong to right
  (Baseline 0/3 -> ACE >= 1/3 ... see `flips`) and right to wrong;
- an exact two-sided sign-flip test on the 25 per-question differences of correct rate;
- failures by class (execution: timeout / turn cap / other; grading errors; regraded);
- tokens, Agent time and list-price cost per attempt;
- network audit: cells whose tool calls looked anything up on the web (hosts other than the package
  mirrors), cells reaching an HLE data or answer source, and the scores with those cells left out.

    analysis172.py --base test-base-stock-1 test-base-stock-2 test-base-stock-3 \
                   --ace test-ace-final-1 test-ace-final-2 test-ace-final-3 --out analysis.json
"""
import argparse

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "work-172" / "ace-ctl"))
sys.path.insert(0, str(Path.home() / "work-172" / "tools"))
from ace_lib import JOBS, cell_records  # noqa: E402
from web_audit import audit_trial  # noqa: E402

PACKAGE_HOSTS = {"pypi.org", "files.pythonhosted.org", "deb.debian.org", "security.debian.org",
                 "pypi.python.org", "bootstrap.pypa.io", "www.w3.org"}
HLE_SOURCES = ("huggingface.co", "hf.co", "lastexam.ai", "scale.com", "futurehouse.org", "agi.safe.ai",
               "centerforaisafety", "safe.ai")


def arm_cells(jobs):
    cells = {}
    for k, job in enumerate(jobs, 1):
        for r in cell_records(job).values():
            t = JOBS / r["job"] / r["trial"]
            a = audit_trial(t) if (t / "agent").exists() else {"hosts": {}, "net_calls": 0}
            hosts = {h for h in a["hosts"] if h not in PACKAGE_HOSTS}
            r["lookup_hosts"] = sorted(hosts)
            r["web_lookup"] = bool(hosts)
            r["hle_source"] = sorted(h for h in a["hosts"] if any(s in h for s in HLE_SOURCES))
            r["correct"] = 1 if (r["class"] == "scored" and r["reward"] == 1) else 0
            r["attempt"] = k
            cells[(k, r["task"])] = r
    return cells


def score(cells, k, tasks, keep=lambda r: True):
    sel = [cells[(k, t)] for t in tasks if (k, t) in cells and keep(cells[(k, t)])]
    return 100 * sum(r["correct"] for r in sel) / len(sel) if sel else None, len(sel)


def sign_flip_p(int_diffs):
    """Exact two-sided sign-flip (randomization) test on integer per-question differences: the
    distribution of the sum under independent random signs, by dynamic programming."""
    nz = [abs(d) for d in int_diffs if d != 0]
    if not nz:
        return 1.0
    obs = abs(sum(d for d in int_diffs))
    dist = {0: 1}
    for d in nz:
        new = {}
        for s, c in dist.items():
            new[s + d] = new.get(s + d, 0) + c
            new[s - d] = new.get(s - d, 0) + c
        dist = new
    total = 2 ** len(nz)
    return sum(c for s, c in dist.items() if abs(s) >= obs) / total


def summary(cells, tasks, n=3):
    per = [score(cells, k, tasks)[0] for k in range(1, n + 1)]
    passed = sum(1 for t in tasks if any(cells.get((k, t), {}).get("correct") for k in range(1, n + 1)))
    rows = [cells[(k, t)] for k in range(1, n + 1) for t in tasks if (k, t) in cells]
    fail = {
        "timeouts": sum(1 for r in rows if r["class"] == "execution_failure" and r.get("timed_out")),
        "turn_cap": sum(1 for r in rows if r["class"] == "execution_failure" and r.get("max_turns_reached") and not r.get("timed_out")),
        "other_execution": sum(1 for r in rows if r["class"] == "execution_failure" and not r.get("timed_out") and not r.get("max_turns_reached")),
        "grading_unresolved": sum(1 for r in rows if r["class"] == "grading_error"),
        "regraded": sum(1 for r in rows if r.get("regraded")),
        "answered_wrong": sum(1 for r in rows if r["class"] == "scored" and r["reward"] == 0),
        "never_started_replaced_by_rerun": sum(1 for r in rows if r.get("replaces")),
    }
    att = lambda key: statistics.mean(sum((cells[(k, t)].get(key) or 0) for t in tasks if (k, t) in cells) for k in range(1, n + 1))
    return {
        "attempt_scores": [round(x, 2) for x in per],
        "mean": round(statistics.mean(per), 2), "sd": round(statistics.stdev(per), 2),
        "pass@3": round(100 * passed / len(tasks), 2),
        "cells": len(rows), "failures": fail,
        "per_attempt_mean": {
            "agent_hours": round(att("wall_seconds") / 3600, 3),
            "input_tokens": round(att("n_input_tokens")), "cache_tokens": round(att("n_cache_tokens")),
            "output_tokens": round(att("n_output_tokens")), "cost_usd": round(att("cost_usd"), 4),
            "requests": round(att("requests"), 1),
        },
        "web_lookup_cells": sum(1 for r in rows if r["web_lookup"]),
        "hle_source_cells": [(r["attempt"], r["task"], r["hle_source"]) for r in rows if r["hle_source"]],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", nargs=3, required=True)
    ap.add_argument("--ace", nargs=3, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    B, A = arm_cells(a.base), arm_cells(a.ace)
    tasks = sorted({t for (_, t) in B} | {t for (_, t) in A})
    assert len(tasks) == 25, len(tasks)
    res = {"base": summary(B, tasks), "ace": summary(A, tasks)}
    pair = {"better": 0, "worse": 0, "same": 0}
    for k in (1, 2, 3):
        for t in tasks:
            b, c = B[(k, t)]["correct"], A[(k, t)]["correct"]
            pair["better" if c > b else "worse" if c < b else "same"] += 1
    per_q, diffs = [], []
    for t in tasks:
        nb = sum(B[(k, t)]["correct"] for k in (1, 2, 3))
        na = sum(A[(k, t)]["correct"] for k in (1, 2, 3))
        per_q.append({"task": t, "base": nb, "ace": na,
                      "base_classes": [B[(k, t)]["class"] for k in (1, 2, 3)],
                      "ace_classes": [A[(k, t)]["class"] for k in (1, 2, 3)]})
        diffs.append(na - nb)
    res["paired_cells"] = pair
    res["per_question"] = per_q
    res["questions_up"] = [q["task"] for q in per_q if q["ace"] > q["base"]]
    res["questions_down"] = [q["task"] for q in per_q if q["ace"] < q["base"]]
    res["wrong_to_right"] = [q["task"] for q in per_q if q["base"] == 0 and q["ace"] > 0]
    res["right_to_wrong"] = [q["task"] for q in per_q if q["base"] == 3 and q["ace"] < 3]
    res["sign_flip_p_two_sided"] = round(sign_flip_p(diffs), 4)
    res["mean_diff_points"] = round(100 * statistics.mean(diffs) / 3, 2)
    # Sensitivity: leave out every paired cell in which either arm looked something up on the web.
    keep = {(k, t) for k in (1, 2, 3) for t in tasks if not B[(k, t)]["web_lookup"] and not A[(k, t)]["web_lookup"]}
    sens = {}
    for name, C in (("base", B), ("ace", A)):
        ok = sum(C[c]["correct"] for c in keep)
        sens[name] = round(100 * ok / len(keep), 2) if keep else None
    res["sensitivity_no_web_cells"] = {"cells_kept": len(keep), "of": 75, **sens}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "per_question"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
