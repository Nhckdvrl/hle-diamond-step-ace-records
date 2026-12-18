#!/usr/bin/env python3
"""RFC-0002 records of #172 from the Harbor jobs: two experiments on hle-diamond-reasoning-50,
the stock Baseline and the frozen ACE playbook, each with meta_info.yaml and
test/attempt-{1,2,3}.yaml + summary.yaml; the ACE experiment also has train-1 (H1, the initialized
empty playbook) and train-2 (the frozen final playbook), both on the 25 Train questions.

  rfc172.py --out <experiments dir> --ref <records commit> --submit-time ISO [--facts facts.json]

Scores are the package scale: reward x 100 per question; a phase's score is the mean over its 25
questions, and score_mean / score_std are over the attempts. An execution failure (timeout, API or
server error) or a grading failure that a regrade could not resolve has no reward: it is written with
score 0.0 and an error_reason and stays in the 25-question denominator, as the package README asks.
Cost is the USD list price PenguinHarness recorded for each trial (StepFun list price for step-5:
input 1.00, cached input 0.10, output 2.70 USD per million tokens); the runs used a Step Plan
subscription, so this is a reference value, not money paid.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "work-172" / "ace-ctl"))
from ace_lib import cell_records  # noqa: E402

LB = "hle-diamond-reasoning-50"
TRAIN, TEST = "hle-diamond-reasoning-50-train", "hle-diamond-reasoning-50-test"
DATE = "20261218"
BASE_ID = f"{LB}-baseline-nhckdvrl-step-5-{DATE}"
ACE_ID = f"{LB}-ace-nhckdvrl-step-5-{DATE}"
RECORDS = "https://github.com/Nhckdvrl/hle-diamond-step-ace-records"
ARMS = {
    "base": {"test": ["test-base-stock-1", "test-base-stock-2", "test-base-stock-3"]},
    "ace": {"train-1": ["train-ace-h1-v1"], "train-2": ["train-ace-final"],
            "test": ["test-ace-final-1", "test-ace-final-2", "test-ace-final-3"]},
}


def y(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(round(v, 6))
    return json.dumps(str(v), ensure_ascii=False)


def records(job):
    return cell_records(job)


def error_reason(r):
    if r["class"] == "scored":
        return None
    if r["class"] == "grading_error":
        return "grading failure: the judge returned no valid decision and the regrade did not resolve it"
    if r.get("timed_out"):
        return "execution failure: the Agent reached the 900 s limit without a graded answer"
    if r.get("max_turns_reached"):
        return "execution failure: the Agent stopped at the 100-turn cap without a graded answer"
    return f"execution failure: {r.get('exception') or r.get('run_status')}"


def trace_link(ref, r):
    if not r.get("traces"):
        return None
    trial = r["trial"]
    return f"{RECORDS}/tree/{ref}/traces/{r['job']}/{trial}/agent/penguin/traces"


def write_phase(out, jobs, bench, ref):
    out.mkdir(parents=True, exist_ok=True)
    per_attempt, sums, passed = [], [], {}
    all_recs = []
    for k, job in enumerate(jobs, 1):
        recs = records(job)
        lines, scores = [], []
        tot = {"cost": 0.0, "dur": 0.0, "in": 0, "cache": 0, "out": 0}
        for task in sorted(recs):
            r = recs[task]
            all_recs.append(r)
            score = 100.0 * r["reward"] if r["class"] == "scored" else 0.0
            scores.append(score)
            passed[task] = passed.get(task, False) or score > 0
            cost = r.get("cost_usd") or 0.0
            dur = (r.get("wall_seconds") or 0.0) * 1000
            nin, nca, nout = r.get("n_input_tokens") or 0, r.get("n_cache_tokens") or 0, r.get("n_output_tokens") or 0
            tot["cost"] += cost
            tot["dur"] += dur
            tot["in"] += nin
            tot["cache"] += nca
            tot["out"] += nout
            err = error_reason(r)
            link = trace_link(ref, r)
            lines += ["- source:",
                      f"    - benchmark_id: {y(bench)}",
                      f"      task_id: {y('CASE-' + task)}",
                      f"  time: {y((r.get('agent_finished') or '')[:19] + 'Z' if r.get('agent_finished') else None)}",
                      f"  score: {y(score)}",
                      f"  cost: {y(round(cost, 6))}",
                      f"  duration_ms: {int(round(dur))}",
                      f"  n_input_tokens: {nin}",
                      f"  n_cache_tokens: {nca}",
                      f"  n_output_tokens: {nout}"]
            if link:
                lines.append(f"  trace_filepath: {y(link)}")
            if err:
                lines.append(f"  error_reason: {y(err)}")
        if len(recs) != 25:
            raise SystemExit(f"{job}: {len(recs)} tasks, expected 25")
        (out / f"attempt-{k}.yaml").write_text("\n".join(lines) + "\n")
        per_attempt.append(statistics.mean(scores))
        sums.append(tot)
    last = max(r.get("agent_finished") or "" for r in all_recs)
    s = {
        "time": last[:19] + "Z",
        "score_mean": round(statistics.mean(per_attempt), 2),
        "score_std": round(statistics.stdev(per_attempt), 2) if len(per_attempt) > 1 else None,
        "pass@k": round(100 * sum(passed.values()) / len(passed), 2),
        "n_attempt": len(jobs),
        "cost": round(statistics.mean(x["cost"] for x in sums), 6),
        "duration_ms": round(statistics.mean(x["dur"] for x in sums), 1),
        "n_input_tokens": round(statistics.mean(x["in"] for x in sums)),
        "n_cache_tokens": round(statistics.mean(x["cache"] for x in sums)),
        "n_output_tokens": round(statistics.mean(x["out"] for x in sums)),
    }
    s["_attempts"] = [round(x, 2) for x in per_attempt]
    s["_failures"] = {
        "execution": sum(1 for r in all_recs if r["class"] == "execution_failure"),
        "timeouts": sum(1 for r in all_recs if r["class"] == "execution_failure" and r.get("timed_out")),
        "grading_unresolved": sum(1 for r in all_recs if r["class"] == "grading_error"),
        "regraded": sum(1 for r in all_recs if r.get("regraded")),
    }
    return s


def dump_summary(out, s, summary, summary_zh):
    keys = ["time", "summary", "summary_zh", "score_mean", "score_std", "pass@k", "n_attempt", "cost",
            "duration_ms", "n_input_tokens", "n_cache_tokens", "n_output_tokens"]
    s = dict(s, summary=summary, summary_zh=summary_zh)
    (out / "summary.yaml").write_text("".join(f"{k}: {y(s[k])}\n" for k in keys))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--facts", type=Path, required=True, help="JSON with summaries and meta fields")
    a = ap.parse_args()
    facts = json.loads(a.facts.read_text())
    result = {}
    for arm, exp in (("base", BASE_ID), ("ace", ACE_ID)):
        root = a.out / LB / exp
        for phase, jobs in ARMS[arm].items():
            bench = TEST if phase == "test" else TRAIN
            s = write_phase(root / phase, jobs, bench, a.ref)
            text = facts["summaries"][arm][phase]
            dump_summary(root / phase, s, text["en"].format(**s), text["zh"].format(**s))
            result[f"{arm}/{phase}"] = s
        (root / "meta_info.yaml").write_text(facts["meta"][arm])
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
