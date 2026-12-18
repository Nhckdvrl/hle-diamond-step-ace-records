#!/usr/bin/env python3
"""Token and list-price cost of every model call in #172, split by role and phase.

- solver (Step-5 via PenguinHarness): every trial of every job, failed and discarded ones
  included, from the trial's own usage (Harbor agent_result) at the MMSP list price of
  stepfun/step-5 (USD per million tokens: uncached input 1.00, cached input 0.10, output 2.70);
- ACE optimizer (Reflector and Curator, Step-5 direct on Step Plan): every role call, retries
  included, from the provider's usage at the same price;
- judge (grade.py, deepseek-v4.1-flash-1017 on Penguin Go): every judge call recorded in a
  grading.json or regrade, at the MMSP list price of DeepSeek-V4.1-Flash-1017 (USD per million:
  uncached input 0.15, cached input 0.003, output 0.60).

    costs172.py   (prints a JSON summary)
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path.home() / "work-172" / "ace-ctl"))
from ace_lib import JOBS, OUT, job_trials, trial_record  # noqa: E402

STEP = (1.00, 0.10, 2.70)
JUDGE = (0.15, 0.003, 0.60)


def phase_of(job):
    if job.startswith("test-"):
        return "test"
    if job.startswith("ace-s"):
        return "ace-training-cells"
    if job.startswith("smoke"):
        return "smoke"
    return "train-measurements"


def price(p, uncached, cached, out):
    return (uncached * p[0] + cached * p[1] + out * p[2]) / 1e6


def main():
    solver = defaultdict(lambda: defaultdict(float))
    judge = defaultdict(lambda: defaultdict(float))
    for jd in sorted(p for p in JOBS.iterdir() if p.is_dir()):
        ph = phase_of(jd.name)
        for t in job_trials(jd):
            r = trial_record(t)
            s = solver[ph]
            s["trials"] += 1
            s["input"] += r["n_input_tokens"] or 0
            s["cached"] += r["n_cache_tokens"] or 0
            s["output"] += r["n_output_tokens"] or 0
            s["usd_recorded"] += r["cost_usd"] or 0
            s["agent_seconds"] += r["wall_seconds"] or 0
            for g in (t / "verifier" / "grading.json", t / "regrade" / "grading.json"):
                if g.exists():
                    for a in (json.loads(g.read_text()).get("judge_attempts") or []):
                        u = a.get("usage") or {}
                        j = judge[ph]
                        j["calls"] += 1
                        pt = u.get("prompt_tokens") or 0
                        ca = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0
                        ot = u.get("completion_tokens") or 0
                        j["input"] += pt
                        j["cached"] += ca
                        j["output"] += ot
                        j["usd"] += price(JUDGE, pt - ca, ca, ot)
    for s in solver.values():
        s["usd_list_price"] = price(STEP, s["input"] - s["cached"], s["cached"], s["output"])
    roles = defaultdict(float)
    for f in sorted((OUT / "roles").glob("s*-*-[0-9].json")):
        rec = json.loads(f.read_text())
        role = "reflector" if "-reflector-" in f.name else "curator"
        for a in rec.get("attempts", []):
            u = a.get("usage") or {}
            if not u:
                roles[role + "_failed_attempts"] += 1
                continue
            pt, ot = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
            ca = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            roles[role + "_calls"] += 1
            roles["input"] += pt
            roles["cached"] += ca
            roles["output"] += ot
            roles["usd"] += price(STEP, pt - ca, ca, ot)
    out = {"solver": {k: dict(v) for k, v in solver.items()}, "ace_optimizer": dict(roles),
           "judge": {k: dict(v) for k, v in judge.items()}}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
