#!/usr/bin/env python3
"""Build the two record trees of #172 from the Harbor jobs and the ACE run.

public/  (Nhckdvrl/hle-diamond-step-ace-records, public)
  traces/<job>/<trial>/agent/penguin/traces/**.jsonl   question-withheld copies (redact_trace.py)
  trials/<job>.jsonl            one line per trial: class, reward, tokens, cost, time, grading method,
                                judge usage, network audit; no answer text, no judge explanation
  ace/experiment.yaml, ace/training_order.json, ace/progress.log
  ace/playbook/v<k>.yaml        every published rules.yaml
  ace/samples/<i>.json          per training sample: cells (metadata only), tags, ADDs, versions
  ace/roles/s<i>-reflection.json, s<i>-curation.json   the parsed role replies (no request text)
  raw-sha256.txt                SHA-256 of every raw trace and role record kept in private/
  tools/                        the scripts used
private/ (Nhckdvrl/hle-diamond-step-ace-raw, private)
  traces/... raw trace files; ace/roles/*.json full role requests and replies (they quote questions)

Absolute host paths are rewritten to <work>/...; nothing reads a credential.

    export_records.py <out dir> <job> [<job> ...]
"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "work-172" / "ace-ctl"))
sys.path.insert(0, str(Path.home() / "work-172" / "tools"))
from ace_lib import HLE, JOBS, OUT, job_trials, sha256, trial_record  # noqa: E402
from redact_trace import redact, scrub_list, scrub_text  # noqa: E402
from web_audit import audit_trial  # noqa: E402

WORK = str(Path.home() / "work-172")
DROP = {"answer", "traces"}


SCRUB = scrub_list()


def clean(obj):
    if isinstance(obj, str):
        obj = scrub_text(obj, SCRUB)
        return obj.replace(WORK, "<work>").replace(str(Path.home()), "<home>")
    if isinstance(obj, list):
        return [clean(x) for x in obj]
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items() if k not in DROP}
    return obj


def main():
    out = Path(sys.argv[1])
    pub, priv = out / "public", out / "private"
    raw_sums = []
    for job in sys.argv[2:]:
        split = "test" if job.startswith("test-") else "train"
        lines = []
        for t in job_trials(JOBS / job):
            rec = trial_record(t)
            rec["network_audit"] = audit_trial(t) if (t / "agent").exists() else None
            gj = t / "verifier" / "grading.json"
            if gj.exists():
                g = json.loads(gj.read_text())
                rec["verifier_grading"] = {k: g.get(k) for k in ("status", "reward", "method", "judge_model",
                                                                 "response_model", "judge_usage", "judge_attempts", "error_type")}
            rg = t / "regrade" / "grading.json"
            if rg.exists():
                g = json.loads(rg.read_text())
                rec["regrade_grading"] = {k: g.get(k) for k in ("status", "reward", "method", "judge_model",
                                                                "response_model", "judge_usage", "error_type")}
            rec["job"] = job
            task = HLE / "generated" / split / "tasks" / rec["task"]
            withheld = 0
            for tr in rec.get("traces") or []:
                rel = Path(tr).relative_to(JOBS)
                (priv / "traces" / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tr, priv / "traces" / rel)
                raw_sums.append(f"{sha256(tr)}  traces/{rel}")
                withheld += redact(task, tr, pub / "traces" / rel)
            rec["trace_fields_withheld"] = withheld
            lines.append(json.dumps(clean(rec), ensure_ascii=False))
        (pub / "trials").mkdir(parents=True, exist_ok=True)
        (pub / "trials" / f"{job}.jsonl").write_text("".join(l + "\n" for l in lines))
    # ACE run
    ace = pub / "ace"
    (ace / "playbook").mkdir(parents=True, exist_ok=True)
    (ace / "samples").mkdir(parents=True, exist_ok=True)
    (ace / "roles").mkdir(parents=True, exist_ok=True)
    for name in ("experiment.yaml", "training_order.json", "progress.log", "final.json"):
        if (OUT / name).exists():
            (ace / name).write_text(clean((OUT / name).read_text()))
    for f in sorted((OUT / "playbook").glob("v*.yaml")):
        shutil.copyfile(f, ace / "playbook" / f.name)
    for f in sorted((OUT / "samples").glob("*.json")):
        (ace / "samples" / f.name).write_text(json.dumps(clean(json.loads(f.read_text())), ensure_ascii=False, indent=1))
    for f in sorted((OUT / "roles").glob("*.json")):
        if f.name.endswith(("-reflection.json", "-curation.json")):
            (ace / "roles" / f.name).write_text(json.dumps(clean(json.loads(f.read_text())), ensure_ascii=False, indent=1))
        else:
            (priv / "ace" / "roles").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, priv / "ace" / "roles" / f.name)
            raw_sums.append(f"{sha256(f)}  ace/roles/{f.name}")
    (pub / "raw-sha256.txt").write_text("\n".join(sorted(raw_sums)) + "\n")
    print(f"public {sum(1 for _ in pub.rglob('*') if _.is_file())} files, private {sum(1 for _ in priv.rglob('*') if _.is_file())} files")


if __name__ == "__main__":
    main()
