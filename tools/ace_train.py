"""Scripted controller for ACE's sequential offline training (ace-rsi-toolkit 0.2.19-rc.2, SKILL.md
"Train the playbook"), on the 25 HLE-Diamond Train questions as Harbor cases.

Per sample, in the sorted training order: Generate one cell on the current playbook; Reflect on it
(Harbor cases skip regeneration: one reflection per sample); publish the counter updates; Curate and
publish the ADD operations; Observe one more cell on the updated playbook. The observation of sample
i and the generation of sample i+1 run on the same frozen State version and are launched together
(a declared adaptation; both read an immutable State archive packed before launch).

Resumable: a finished sample is recorded in OUT/samples/<i>.json and skipped on restart.
"""
import datetime as dt
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

from ace_lib import (HLE, JOBS, OUT, PLAYBOOK, RUN, STATE, job_trials, pack_state, parse_json_object, role_call,
                     rules_used_from_trace, run_job, set_state_version, sha256, skill_section, snapshot,
                     state_version, trace_transcript, trial_record, utc)

TASKS = HLE / "generated" / "train" / "tasks"
ORDER = sorted(p.name for p in TASKS.iterdir() if p.is_dir())
BUDGET_TOKENS = 80000
LOCK = threading.Lock()
RUNS = {}


def log(msg):
    line = f"{utc()} {msg}"
    print(line, flush=True)
    with open(OUT / "progress.log", "a") as f:
        f.write(line + "\n")


def next_run(case):
    with LOCK:
        RUNS[case] = RUNS.get(case, 0) + 1
        return RUNS[case]


def regrade(case, trial_dir):
    """grade.py on the saved answer (README: a grading_error is regraded without rerunning the solver)."""
    tdir = TASKS / case
    outdir = Path(trial_dir) / "regrade"
    outdir.mkdir(exist_ok=True)
    ans = Path(trial_dir) / "verifier" / "answer.txt"
    subprocess.run([sys.executable, str(tdir / "tests" / "grade.py"), "--reference", str(tdir / "tests" / "reference.json"),
                    "--answer", str(ans), "--judge-config", str(tdir / "tests" / "judge.json"), "--output", str(outdir)],
                   check=False)
    g = outdir / "grading.json"
    return json.loads(g.read_text()) if g.exists() else None


def timeout_to_incorrect(rec):
    """A training cell whose Target ran until the 900 s cap (status timeout) started and acted, so it is
    not rerun: training treats it as an incorrect execution (score 0) and reflects on it. Declared
    adaptation; the frozen measurements still count a timeout as an execution failure."""
    if rec.get("class") == "execution_failure" and rec.get("run_status") == "timeout" and rec.get("timed_out"):
        rec["class"], rec["reward"], rec["training_note"] = "timeout_incorrect", 0.0, "timed out at the 900 s cap"
    elif rec.get("class") == "execution_failure" and rec.get("max_turns_reached"):
        rec["class"], rec["reward"], rec["training_note"] = "timeout_incorrect", 0.0, "stopped at the 100-turn cap"
    return rec


def adopt(i, label):
    """On restart, a finished scored or timed-out cell of this sample and label is used, not rerun."""
    found = None
    for jd in sorted(JOBS.glob(f"ace-s{i:02d}-{label}-*"), key=lambda p: int(p.name.rsplit("-r", 1)[1])):
        if not jd.is_dir():
            continue
        trials = job_trials(jd)
        if not trials:
            continue
        rec = timeout_to_incorrect(trial_record(trials[0]))
        if rec["class"] in ("scored", "timeout_incorrect"):
            rec.update({"job": jd.name, "label": label, "run": int(jd.name.rsplit("-r", 1)[1]), "adopted": True,
                        "trial_dir": str(trials[0])})
            found = rec
    return found


def cell(i, case, label):
    """One training cell on the State as it is now; retried only on execution failure."""
    tries = []
    for attempt in range(3):
        while True:  # never reuse a job name, also across restarts
            run = next_run(case)
            job = f"ace-s{i:02d}-{label}-{case.split('-', 1)[1][:8]}-r{run}"
            if not (JOBS / job).exists():
                break
        version = state_version()
        tar = RUN / "tars" / f"{job}.agent-state.tar.gz"
        with LOCK:
            tar_sha = pack_state(tar)
        t0 = time.time()
        jd = run_job(job, TASKS / case, state_tar=tar)
        trials = job_trials(jd)
        rec = trial_record(trials[0]) if trials else {"class": "execution_failure", "exception": "no trial"}
        rec.update({"job": job, "label": label, "run": run, "state_version": version, "state_tar_sha256": tar_sha,
                    "trial_dir": str(trials[0]) if trials else None, "controller_seconds": round(time.time() - t0, 1)})
        tar.unlink(missing_ok=True)
        if rec["class"] == "grading_error":
            g = regrade(case, rec["trial_dir"])
            rec["regrade"] = g
            if g and g.get("status") == "graded":
                rec["class"], rec["reward"] = "scored", g["reward"]
        timeout_to_incorrect(rec)
        tries.append(rec)
        log(f"sample {i} {label} {case} run{run} v{version}: {rec['class']} reward={rec.get('reward')}")
        if rec["class"] in ("scored", "timeout_incorrect"):
            return rec, tries
    return None, tries


def load_rules():
    return yaml.safe_load((PLAYBOOK / "rules.yaml").read_text()) or {"entries": []}


def publish(rules, reason):
    """Write rules.yaml, bump the Skill's date version and the State version, snapshot, copy to OUT."""
    text = yaml.safe_dump(rules, sort_keys=False, allow_unicode=True, width=100000)
    if text == (PLAYBOOK / "rules.yaml").read_text():
        return None
    if len(text) / 4 > BUDGET_TOKENS:
        raise RuntimeError("playbook token budget exceeded")
    (PLAYBOOK / "rules.yaml").write_text(text)
    skill = (PLAYBOOK / "SKILL.md").read_text()
    lines = skill.split("\n")
    idx = next(k for k, l in enumerate(lines) if l.startswith("version: "))
    cur = lines[idx].split(": ", 1)[1].strip()
    today = dt.date.today().strftime("%Y.%m.%d")
    lines[idx] = "version: " + (f"{today}.{int(cur.rsplit('.', 1)[1]) + 1}" if cur.startswith(today + ".") else f"{today}.1")
    (PLAYBOOK / "SKILL.md").write_text("\n".join(lines))
    v = state_version() + 1
    set_state_version(v)
    assert yaml.safe_load(text) == rules
    snap = snapshot(v)
    shutil.copyfile(PLAYBOOK / "rules.yaml", OUT / "playbook" / f"v{v}.yaml")
    log(f"published v{v} ({reason}); snapshot {snap[:12]}")
    return v


def reflect(i, case, rec):
    statement = (TASKS / case / "instruction.md").read_text()
    traces = rec.get("traces") or []
    used = rules_used_from_trace(traces) if traces else None
    system = ("Act as the ACE Reflector, following these instructions (ace-rsi-toolkit SKILL.md, section "
              "\"Reflector\"). Every input is given inline below instead of as a file path. Reply with the JSON only.\n\n"
              + skill_section("Reflector"))
    user = "\n".join([
        "statement:\n" + statement,
        f"execution: session {rec['trial']}, score {100 * rec['reward']:.0f}, correct {'true' if rec['reward'] == 1 else 'false'}"
        + (f" ({rec['training_note']}; no final answer was graded)" if rec.get("training_note") else ""),
        "trace:\n" + trace_transcript(traces),
        "rules_used: " + (used if used is not None else "(the Target wrote no ace-rules-used.txt; treat as none)"),
        "playbook:\n" + (PLAYBOOK / "rules.yaml").read_text(),
    ])
    ids = {e["id"] for e in load_rules()["entries"]}
    for attempt in range(3):
        reply = role_call(system, user, OUT / "roles" / f"s{i:02d}-reflector-{attempt}.json")
        try:
            r = parse_json_object(reply["content"])
            need = {"error_identification", "root_cause_analysis", "correct_approach", "key_insight", "bullet_tags"}
            if not need <= set(r) or not isinstance(r["bullet_tags"], list):
                raise ValueError("schema")
            r["bullet_tags"] = [t for t in r["bullet_tags"] if isinstance(t, dict) and t.get("id") in ids
                                and t.get("tag") in ("helpful", "harmful", "neutral")]
            r["_rules_used"] = used
            r["_usage"] = reply["usage"]
            return r
        except Exception as e:
            log(f"sample {i} reflector reply unparsable ({e}); asking again")
    raise RuntimeError("reflector failed")


def curate(i, case, reflection):
    statement = (TASKS / case / "instruction.md").read_text()
    refl = {k: v for k, v in reflection.items() if not k.startswith("_")}
    system = ("Act as the ACE Curator, following these instructions (ace-rsi-toolkit SKILL.md, section "
              "\"Curator\"). Every input is given inline below instead of as a file path. Reply with the JSON only.\n\n"
              + skill_section("Curator"))
    user = "\n".join([
        "playbook:\n" + (PLAYBOOK / "rules.yaml").read_text(),
        "reflection:\n" + json.dumps(refl, ensure_ascii=False, indent=1),
        "statement:\n" + statement,
        f"progress: sample {i} of {len(ORDER)}, epoch 1 of 1; playbook token budget {BUDGET_TOKENS}",
    ])
    for attempt in range(3):
        reply = role_call(system, user, OUT / "roles" / f"s{i:02d}-curator-{attempt}.json")
        try:
            c = parse_json_object(reply["content"])
            if not isinstance(c.get("operations"), list):
                raise ValueError("schema")
            c["_usage"] = reply["usage"]
            return c
        except Exception as e:
            log(f"sample {i} curator reply unparsable ({e}); asking again")
    raise RuntimeError("curator failed")


def main():
    (OUT / "samples").mkdir(parents=True, exist_ok=True)
    for f in sorted((OUT / "samples").glob("*.json")):
        d = json.loads(f.read_text())
        for t in d.get("cells", []):
            RUNS[d["case"]] = max(RUNS.get(d["case"], 0), t.get("run", 0))
    (OUT / "training_order.json").write_text(json.dumps(ORDER, indent=1))
    prefetched = None
    observers = []
    for i, case in enumerate(ORDER, 1):
        done = OUT / "samples" / f"{i:02d}.json"
        if done.exists():
            continue
        sample = {"sample": i, "case": case, "start": utc(), "version_before": state_version(), "cells": []}
        if prefetched and prefetched[0] == i:
            th, box = prefetched[1], prefetched[2]
            th.join()
            gen, tries = box["result"]
        else:
            gen = adopt(i, "gen")
            if gen is not None:
                gen["state_version"] = gen.get("state_version") or state_version()
                tries = [gen]
                log(f"sample {i} gen adopted from {gen['job']}: {gen['class']} reward={gen['reward']}")
            else:
                gen, tries = cell(i, case, "gen")
        sample["cells"] += tries
        if gen is None:
            sample["stop"] = "evaluation_failed after 3 launches"
            done.write_text(json.dumps(sample, ensure_ascii=False, indent=1))
            log(f"STOP at sample {i}: evaluation failed")
            break
        sample["generate"] = {"reward": gen["reward"], "version": gen["state_version"]}
        # Reflect, then publish the counters its tags give.
        r = reflect(i, case, gen)
        (OUT / "roles" / f"s{i:02d}-reflection.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
        rules = load_rules()
        by_id = {e["id"]: e for e in rules["entries"]}
        for t in r["bullet_tags"]:
            if t["tag"] in ("helpful", "harmful"):
                by_id[t["id"]][t["tag"]] += 1
        sample["tags"] = r["bullet_tags"]
        sample["version_after_tags"] = publish(rules, f"sample {i} counters") or state_version()
        # Curate and publish the ADD operations.
        c = curate(i, case, r)
        (OUT / "roles" / f"s{i:02d}-curation.json").write_text(json.dumps(c, ensure_ascii=False, indent=1))
        rules = load_rules()
        n = max([int(e["id"].split("-")[1]) for e in rules["entries"]] + [0])
        added, dropped = [], []
        src_id = case.split("-", 1)[1]
        for op in c["operations"]:
            if not isinstance(op, dict) or op.get("type") != "ADD" or not op.get("content"):
                dropped.append({"op": op, "why": "not an ADD with content"})
                continue
            if src_id in op["content"] or case in op["content"]:
                dropped.append({"op": op, "why": "names a case id"})
                continue
            n += 1
            entry = {"id": f"r-{n:04d}", "section": op.get("section") or "general", "content": op["content"],
                     "helpful": 0, "harmful": 0}
            rules["entries"].append(entry)
            added.append(entry["id"])
        sample["added"], sample["dropped"] = added, dropped
        sample["version_after_curation"] = publish(rules, f"sample {i} curation, {len(added)} ADD") or state_version()
        # Observe sample i and generate sample i+1 together, on the same published State.
        obs_box = {}

        def observe(i=i, case=case, box=obs_box):
            box["result"] = cell(i, case, "obs")
        th = threading.Thread(target=observe)
        th.start()
        observers.append((i, th, obs_box))
        time.sleep(5)
        if i < len(ORDER):
            nbox = {}

            def gen_next(j=i + 1, c2=ORDER[i], box=nbox):
                box["result"] = cell(j, c2, "gen")
            nth = threading.Thread(target=gen_next)
            nth.start()
            prefetched = (i + 1, nth, nbox)
        th.join()
        obs, otries = obs_box["result"]
        sample["cells"] += otries
        sample["observe"] = {"reward": obs["reward"] if obs else None, "version": sample["version_after_curation"]}
        sample["end"] = utc()
        done.write_text(json.dumps(sample, ensure_ascii=False, indent=1))
        log(f"sample {i} done: gen={sample['generate']['reward']} obs={sample['observe']['reward']} "
            f"+{len(added)} rules, now v{state_version()}")
    if prefetched:
        prefetched[1].join()
    final_v = state_version()
    snap = snapshot(final_v)
    (OUT / "final.json").write_text(json.dumps({"time": utc(), "final_version": final_v, "snapshot_sha256": snap,
                                                "rules_sha256": sha256(PLAYBOOK / "rules.yaml"),
                                                "entries": len(load_rules()["entries"])}, indent=1))
    log(f"training finished: final v{final_v}")


if __name__ == "__main__":
    main()
