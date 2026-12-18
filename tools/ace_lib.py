"""Shared helpers for the scripted ACE controller (ace-rsi-toolkit 0.2.19-rc.2, sequential offline).

Paths are fixed under WORK; nothing here prints a credential. Step is reached only through the
Step Plan base URL read from ~/.config/stepfun.env, and the script refuses any other base URL.
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

WORK = Path.home() / "work-172"
HLE = WORK / "hle-diamond"
JOBS = WORK / "jobs"
JOB_YAML = WORK / "job-step.yaml"
ADAPTER = WORK / "penguin-benchmark-adapter" / "agents"
HARBOR = Path.home() / "work-136" / "bin" / "harbor"
RUN = WORK / "ace-run"
TARGET = RUN / "target"
STATE = TARGET / "agent_state"
PLAYBOOK = STATE / "skills" / "ace-playbook"
OUT = RUN / "out"
SKILL_MD = WORK / "ace" / "pkg" / "package" / "skills" / "ace-rsi-toolkit" / "SKILL.md"
STEP_PLAN = "https://api.stepfun.com/step_plan/v1"
ROLE_MODEL = "step-5"
ROLE_EFFORT = "max"


def utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def step_env():
    env = dict(l.strip().split("=", 1) for l in open(Path.home() / ".config" / "stepfun.env") if "=" in l)
    if env.get("STEPFUN_BASE_URL") != STEP_PLAN:
        raise SystemExit("refusing: Step base URL is not the Step Plan endpoint")
    return env


def state_version():
    text = (STATE / "system_config.yaml").read_text()
    found = re.findall(r"(?m)^version:\s*(\d+)\s*$", text)
    if len(found) != 1:
        raise RuntimeError("system_config.yaml must hold exactly one top-level version")
    return int(found[0])


def set_state_version(v):
    p = STATE / "system_config.yaml"
    text = p.read_text()
    new, n = re.subn(r"(?m)^version:\s*\d+\s*$", f"version: {v}", text, count=1)
    if n != 1:
        raise RuntimeError("could not set version")
    p.write_text(new)
    assert state_version() == v


def pack_state(archive):
    """The adapter's agent_state_tar: contents of agent_state, rooted at '.', no vault/memory/schedule."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "--exclude=./.vault.toml", "--exclude=./memory", "--exclude=./schedule",
                    "-czf", str(archive), "-C", str(STATE), "."], check=True)
    return sha256(archive)


def snapshot(version):
    """TARGET/snapshots/v<version>.tar.gz, entries rooted at agent_state/, never overwritten."""
    snap = TARGET / "snapshots" / f"v{version}.tar.gz"
    if snap.exists():
        return sha256(snap)
    snap.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "--exclude=agent_state/.vault.toml", "-czf", str(snap), "-C", str(TARGET),
                    "agent_state"], check=True)
    return sha256(snap)


# ---------------------------------------------------------------- Harbor cells

def run_job(job, task_path, state_tar=None, n_concurrent=1, log=None):
    """One Harbor job from the HLE data checkout; returns the job directory."""
    cmd = [str(HARBOR), "run", "-c", str(JOB_YAML), "-p", str(task_path), "-n", str(n_concurrent),
           "--job-name", job, "-y", "--extra-docker-compose", str(ADAPTER / "shared-network.yaml")]
    if state_tar:
        cmd += ["--ak", f"agent_state_tar={state_tar}"]
    env = dict(os.environ, PYTHONPATH=str(ADAPTER), PATH=f"{HARBOR.parent}:{os.environ['PATH']}")
    with open(log or (WORK / "logs" / f"{job}.txt"), "w") as fh:
        subprocess.run(cmd, cwd=HLE, env=env, stdout=fh, stderr=subprocess.STDOUT, check=False)
    return JOBS / job


def trial_record(trial_dir):
    """Score, failure class, usage and trace path of one finished trial."""
    r = json.loads((trial_dir / "result.json").read_text())
    ar = r.get("agent_result") or {}
    meta = ar.get("metadata") or {}
    vr = r.get("verifier_result") or {}
    reward = (vr.get("rewards") or {}).get("reward")
    grading = trial_dir / "verifier" / "grading.json"
    gj = json.loads(grading.read_text()) if grading.exists() else None
    exc = r.get("exception_info")
    status = meta.get("status")
    exc_type = (exc or {}).get("exception_type") if isinstance(exc, dict) else None
    # The solver finished and its answer was saved, but the verifier wrote no reward: a grading
    # error (README: regrade the saved answer, keep the original failure), not an execution failure.
    verifier_only = exc_type in (None, "RewardFileNotFoundError") and gj is not None
    if status != "completed" or (exc and not verifier_only):
        klass = "execution_failure"
    elif gj is None or gj.get("status") != "graded" or reward is None:
        klass = "grading_error"
    else:
        klass = "scored"
    regraded = None
    rg = trial_dir / "regrade" / "grading.json"
    if klass == "grading_error" and rg.exists():
        regraded = json.loads(rg.read_text())
        if regraded.get("status") == "graded":
            klass, reward, gj = "scored", regraded["reward"], regraded
    traces = sorted((trial_dir / "agent" / "penguin" / "traces").rglob("*.jsonl")) if (trial_dir / "agent").exists() else []
    answer = trial_dir / "verifier" / "answer.txt"
    ae = r.get("agent_execution") or {}
    # The adapter's max_turns_reached flag can miss a turn-cap abort; the root Trace records it as
    # an `abort` event with error_code max_turns.
    turn_cap = bool(meta.get("max_turns_reached"))
    for tr in traces:
        with open(tr) as fh:
            for line in fh:
                if '"error_code":"max_turns"' in line.replace(" ", ""):
                    turn_cap = True
    return {
        "trial": trial_dir.name, "task": r.get("task_name") or trial_dir.name.split("__")[0],
        "class": klass, "reward": reward if klass == "scored" else None,
        "regraded": regraded is not None,
        "exception": (exc or {}).get("exception_type") if isinstance(exc, dict) else (str(exc)[:200] if exc else None),
        "run_status": status, "timed_out": meta.get("timed_out"), "max_turns_reached": turn_cap,
        "requests": meta.get("requests"), "wall_seconds": meta.get("wall_seconds"),
        "n_input_tokens": ar.get("n_input_tokens"), "n_cache_tokens": ar.get("n_cache_tokens"),
        "n_output_tokens": ar.get("n_output_tokens"), "cost_usd": ar.get("cost_usd"),
        "agent_started": ae.get("started_at"), "agent_finished": ae.get("finished_at"),
        "grading_method": (gj or {}).get("method"), "judge_usage": (gj or {}).get("judge_usage"),
        "answer": answer.read_text() if answer.exists() else None,
        "traces": [str(t) for t in traces],
    }


def job_trials(job_dir):
    return sorted(p for p in job_dir.iterdir() if p.is_dir() and (p / "result.json").exists())


def never_started(rec):
    """The Agent never ran: the in-container PenguinHarness server did not become ready, no request."""
    return rec.get("run_status") == "server_failed" and not rec.get("requests")


def cell_records(job):
    """task -> the record that counts for this job. A cell whose Agent never started is replaced by
    the first rerun (job `<job>-rerun<k>`) that started; the original stays in `replaced`."""
    cells = {}
    for t in job_trials(JOBS / job):
        r = trial_record(t)
        r["job"] = job
        cells[r["task"]] = r
    reruns = sorted(JOBS.glob(f"{job}-rerun*"), key=lambda p: p.name)
    for task, r in list(cells.items()):
        if not never_started(r):
            continue
        for rj in reruns:
            for t in job_trials(rj):
                x = trial_record(t)
                if x["task"] == task and not never_started(x):
                    x["job"] = rj.name
                    x["replaces"] = {"job": job, "trial": r["trial"], "run_status": r["run_status"]}
                    cells[task] = x
                    break
            if cells[task] is not r:
                break
    return cells


# ---------------------------------------------------------------- traces

def _clip(s, n):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[: n // 2] + f"\n…[{len(s) - n} chars elided]…\n" + s[-n // 2:]


def trace_transcript(paths, limit=400_000):
    """A readable rendering of the root Trace (and its child Traces), as the Reflector's trace input."""
    out = []
    for p in paths:
        out.append(f"### trace file {Path(p).name}")
        for line in open(p):
            row = json.loads(line)
            pl = row.get("payload") or {}
            t = row.get("type")
            if t == "session_meta":
                out.append(f"[session_meta] provider={pl.get('provider')} model={pl.get('model_id')}")
            elif t == "model_msg":
                kind = pl.get("type")
                if kind == "text":
                    out.append(f"[{pl.get('role')} text]\n{_clip(pl.get('text', ''), 20000)}")
                elif kind in ("thinking", "reasoning"):
                    out.append(f"[assistant thinking]\n{_clip(pl.get('text') or pl.get('thinking') or '', 12000)}")
                elif kind == "tool_call":
                    out.append(f"[tool_call {pl.get('name')}]\n{_clip(pl.get('arguments', ''), 6000)}")
                elif kind in ("tool_result", "tool_output", "function_call_output", "tool_call_output"):
                    out.append(f"[tool_result]\n{_clip(pl.get('output') or pl.get('text') or pl.get('content') or pl, 6000)}")
                else:
                    out.append(f"[model_msg {kind}]\n{_clip(pl, 4000)}")
            elif t == "event_msg" and pl.get("type") in ("task_end", "error", "compaction", "request_end"):
                if pl.get("type") != "request_end" or pl.get("status") != "completed":
                    out.append(f"[event] {_clip(pl, 600)}")
    text = "\n".join(out)
    return _clip(text, limit)


def rules_used_from_trace(paths):
    """ids the Target wrote to ace-rules-used.txt, read from its tool calls; None when it wrote none."""
    found = None
    for p in paths:
        for line in open(p):
            row = json.loads(line)
            pl = row.get("payload") or {}
            if row.get("type") == "model_msg" and pl.get("type") == "tool_call":
                args = pl.get("arguments") or ""
                if "ace-rules-used.txt" in args:
                    try:
                        a = json.loads(args)
                    except Exception:
                        a = {}
                    content = a.get("content")
                    if content is None:
                        m = re.search(r"(r-\d{4}(?:\s*,\s*r-\d{4})*|none)", args)
                        content = m.group(1) if m else None
                    if content is not None:
                        found = content.strip()
    return found


# ---------------------------------------------------------------- role calls (Step Plan only)

def role_call(system, user, record_path, max_tokens=64000):
    """One Reflector/Curator call on step-5 at reasoning_effort max, streamed; raw request and reply saved."""
    env = step_env()
    body = {"model": ROLE_MODEL, "reasoning_effort": ROLE_EFFORT, "max_tokens": max_tokens, "stream": True,
            "stream_options": {"include_usage": True},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    record = {"time": utc(), "base_url": STEP_PLAN, "request": body, "attempts": []}
    for attempt in range(8):
        t0 = time.time()
        try:
            req = urllib.request.Request(STEP_PLAN + "/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + env["STEPFUN_API_KEY"],
                                                  "Content-Type": "application/json"})
            content, reasoning, usage, model, finish = [], [], None, None, None
            with urllib.request.urlopen(req, timeout=1800) as resp:
                for raw in resp:
                    if not raw.startswith(b"data:"):
                        continue
                    data = raw[5:].strip()
                    if data == b"[DONE]":
                        break
                    ev = json.loads(data)
                    model = ev.get("model") or model
                    usage = ev.get("usage") or usage
                    for ch in ev.get("choices", []):
                        d = ch.get("delta") or {}
                        content.append(d.get("content") or "")
                        reasoning.append(d.get("reasoning_content") or d.get("reasoning") or "")
                        finish = ch.get("finish_reason") or finish
            reply = {"model": model, "finish_reason": finish, "usage": usage, "seconds": round(time.time() - t0, 1),
                     "content": "".join(content), "reasoning": "".join(reasoning)}
            record["attempts"].append({k: v for k, v in reply.items() if k not in ("content", "reasoning")})
            record["reply"] = reply
            Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=1))
            return reply
        except urllib.error.HTTPError as e:
            msg = e.read()[:300].decode("utf-8", "replace")
            record["attempts"].append({"error": f"HTTP {e.code}", "body": msg, "seconds": round(time.time() - t0, 1)})
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(60, 5 * (attempt + 1)))
                continue
            break
        except Exception as e:  # network
            record["attempts"].append({"error": type(e).__name__, "seconds": round(time.time() - t0, 1)})
            time.sleep(10)
    Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=1))
    raise RuntimeError("role call failed")


def parse_json_object(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n|\n```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def skill_section(name):
    """The toolkit SKILL.md section `### <name>`, verbatim, used as the role's instructions."""
    text = SKILL_MD.read_text()
    m = re.search(rf"(?ms)^### {name}\n(.*?)(?=^### |^## )", text)
    sec = m.group(1)
    return sec[sec.index(f"As the {name}"):].strip()
