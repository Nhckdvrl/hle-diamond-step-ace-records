#!/usr/bin/env python3
"""duration_ms of the #172 RFC-0002 records by the benchmark README's definition:
agent_execution.finished_at - agent_execution.started_at, in milliseconds, per trial.

Reads trials/<job>.jsonl of Nhckdvrl/hle-diamond-step-ace-records (`agent_started` and
`agent_finished` are the trial's agent_execution timestamps) and picks the same trial per question
as recompute_scores.py (a cell whose Agent never started counts its first rerun that started).
Each attempt row gets the rounded milliseconds; summary.yaml's duration_ms is the mean over the
attempts of the per-attempt sums of those row values.

--check compares with the attempt and summary files and exits 1 on any difference.
--write rewrites only the duration_ms lines of those files (nothing else changes).
Standard library only.

    python3 recompute_duration.py <records checkout> <benchmark checkout>/experiments/hle-diamond-reasoning-50 (--check | --write)
"""
import argparse
import datetime as dt
import json
import re
import statistics
import sys
from pathlib import Path

PHASES = {
    "hle-diamond-reasoning-50-baseline-nhckdvrl-step-5-20261218/test": ["test-base-stock-1", "test-base-stock-2", "test-base-stock-3"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/train-1": ["train-ace-h1-v1"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/train-2": ["train-ace-final"],
    "hle-diamond-reasoning-50-ace-nhckdvrl-step-5-20261218/test": ["test-ace-final-1", "test-ace-final-2", "test-ace-final-3"],
}


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def never_started(t):
    return t.get("run_status") == "server_failed" and not t.get("requests")


def cells(records, job):
    rows = [json.loads(l) for l in (records / "trials" / f"{job}.jsonl").read_text().splitlines() if l.strip()]
    for rf in sorted((records / "trials").glob(f"{job}-rerun*.jsonl")):
        for x in (json.loads(l) for l in rf.read_text().splitlines() if l.strip()):
            for i, t in enumerate(rows):
                if t["task"] == x["task"] and never_started(t) and not never_started(x):
                    rows[i] = x
    if len(rows) != 25:
        raise SystemExit(f"{job}: {len(rows)} trials, expected 25")
    return {t["task"]: t for t in rows}


def duration_ms(t):
    return int(round((ts(t["agent_finished"]) - ts(t["agent_started"])).total_seconds() * 1000))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records", type=Path)
    ap.add_argument("experiments", type=Path)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true")
    a = ap.parse_args()
    bad = 0
    for name, jobs in PHASES.items():
        sums = []
        for k, job in enumerate(jobs, 1):
            c = cells(a.records, job)
            path = a.experiments / name / f"attempt-{k}.yaml"
            text = path.read_text()
            blocks = re.split(r"(?m)^(?=- source:)", text)
            out, total = [], 0
            for b in blocks:
                m = re.search(r'task_id: "CASE-(HLE-[0-9a-f]+)"', b)
                if not m:
                    out.append(b)
                    continue
                t = c[m.group(1)]
                tr = re.search(r"/traces/([^/]+)/([^/]+)/agent/", b)
                if tr and (tr.group(1), tr.group(2)) != (t["job"], t["trial"]):
                    raise SystemExit(f"{path}: {m.group(1)} links {tr.groups()}, records pick {t['job']}/{t['trial']}")
                ms = duration_ms(t)
                total += ms
                have = int(re.search(r"(?m)^  duration_ms: (\d+)$", b).group(1))
                if a.check and have != ms:
                    bad += 1
                    print(f"MISMATCH {path.name} {m.group(1)}: file {have} vs {ms}")
                out.append(re.sub(r"(?m)^  duration_ms: \d+$", f"  duration_ms: {ms}", b))
            if a.write:
                path.write_text("".join(out))
            sums.append(total)
        mean = round(statistics.mean(sums), 1)
        spath = a.experiments / name / "summary.yaml"
        stext = spath.read_text()
        have = float(re.search(r"(?m)^duration_ms: ([\d.]+)$", stext).group(1))
        if a.check and abs(have - mean) > 0.05:
            bad += 1
            print(f"MISMATCH {name}/summary.yaml: file {have} vs {mean}")
        if a.write:
            spath.write_text(re.sub(r"(?m)^duration_ms: [\d.]+$", f"duration_ms: {mean}", stext))
        print(f"{name}: per-attempt sums {sums} ms, summary duration_ms {mean}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
