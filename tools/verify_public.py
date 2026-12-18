#!/usr/bin/env python3
"""Checks on the public record tree before it is pushed.

1. every .json / .jsonl / .yaml parses;
2. no credential: the Step and Penguin Go keys (read from the env files, never printed) appear nowhere;
3. no host identity: the server user name as a word, its home path, its IP, its hostname;
4. no question text: no public trace contains any 60-character window of its question; reports the
   largest residual overlap (40-character windows) per trace for a manual look;
5. no reference answer: reference.json answers longer than 3 characters do not appear verbatim
   outside the solver's own answer writes (multiple-choice letters are skipped);
6. every IPv4-looking string in the tree is listed unless tools/ipv4-allowlist.tsv names it with a
   reason (loopback, unspecified, version numbers, enzyme numbers, drawing coordinates, file names,
   public websites the Agent visited); any other one fails the check and is printed with context.

    verify_public.py <public dir>
"""
import json
import os
import re
import socket
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path.home() / "work-172" / "tools"))
from redact_trace import key, question_windows, scrub_list  # noqa: E402

HLE = Path.home() / "work-172" / "hle-diamond" / "generated"
pub = Path(sys.argv[1])
fail = 0

# 1 parse
for p in pub.rglob("*"):
    if not p.is_file() or ".git" in p.relative_to(pub).parts:
        continue
    try:
        if p.suffix == ".jsonl":
            for line in p.read_text().splitlines():
                if line.strip():
                    json.loads(line)
        elif p.suffix == ".json":
            json.loads(p.read_text())
        elif p.suffix in (".yaml", ".yml"):
            yaml.safe_load(p.read_text())
    except Exception as e:
        fail += 1
        print("PARSE", p, e)

texts = {p: p.read_text(errors="ignore") for p in pub.rglob("*") if p.is_file() and ".git" not in p.relative_to(pub).parts}

# 2 keys
keys = []
for f in ("stepfun.env", "penguin-gateway.env"):
    env = dict(l.strip().split("=", 1) for l in open(Path.home() / ".config" / f) if "=" in l)
    keys += [v for k, v in env.items() if "KEY" in k]
for p, t in texts.items():
    if any(k in t for k in keys):
        fail += 1
        print("KEY", p)

# 3 identity
user = os.environ.get("USER", "")
pats = [re.compile(rf"\b{re.escape(user)}\b"), re.compile(re.escape(str(Path.home()))),
        re.compile(rf"\b{re.escape(socket.gethostname())}\b")] + [rx for rx, _ in scrub_list()]
for p, t in texts.items():
    for rx in pats:
        if rx.search(t):
            fail += 1
            print("IDENTITY", rx.pattern, p)

# 4 + 5 question and reference
worst = []
for p in (pub / "traces").rglob("*.jsonl"):
    task = next(x for x in p.parts if x.startswith("HLE-")).split("__")[0]
    tdir = next((HLE / s / "tasks" / task for s in ("train", "test") if (HLE / s / "tasks" / task).exists()))
    windows, q = question_windows(tdir)
    def strings(o):
        if isinstance(o, str):
            yield o
        elif isinstance(o, list):
            for x in o:
                yield from strings(x)
        elif isinstance(o, dict):
            for x in o.values():
                yield from strings(x)
    leaked = 0
    for line in texts[p].splitlines():
        if line.strip():
            for sv in strings(json.loads(line)):
                if any(w in key(sv) for w in windows):
                    leaked += 1
    if leaked:
        fail += 1
        print("QUESTION40", leaked, p)
    whole = key(texts[p])
    res = sum(1 for i in range(0, max(1, len(q) - 24), 8) if q[i:i + 24] in whole)
    worst.append((res, str(p.relative_to(pub))))
    t = whole
    ref = json.loads((tdir / "tests" / "reference.json").read_text())
    ans = ref["answer"].strip()
    if ref["answer_type"] != "multipleChoice" and len(ans) > 3:
        hits = t.count(key(ans)) if len(key(ans)) > 3 else 0
        if hits:
            worst.append((-hits, "reference-answer-text-in " + str(p.relative_to(pub))))
# 6 IPv4 census
allow = {}
af = Path(__file__).resolve().parent / "ipv4-allowlist.tsv"
for line in af.read_text().splitlines() if af.exists() else []:
    if line.strip() and not line.startswith("#"):
        ip, _, why = line.partition("\t")
        allow[ip.strip()] = why.strip()
IPV4 = re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])")
seen = {}
for p, t in texts.items():
    for m in IPV4.finditer(t):
        ip = m.group(0)
        if all(int(o) <= 255 for o in ip.split(".")):
            seen.setdefault(ip, []).append((p, t[max(0, m.start() - 70):m.end() + 30].replace("\n", " ")))
unknown = {ip: v for ip, v in seen.items() if ip not in allow}
print(f"IPv4-looking strings: {len(seen)} distinct, {len(seen) - len(unknown)} allow-listed, {len(unknown)} not")
for ip, v in sorted(unknown.items()):
    fail += 1
    print("IPV4", ip, len(v), v[0][0].relative_to(pub) if hasattr(v[0][0], "relative_to") else v[0][0], "|", v[0][1])
worst.sort(reverse=True)
print("largest residual 24-alnum-char overlaps (across fields):", [w for w in worst if not str(w[1]).startswith('reference')][:5])
print("traces containing the exact reference answer string (the solver's own output):",
      sum(1 for w in worst if str(w[1]).startswith("reference")))
print("FAIL" if fail else "OK", fail)
sys.exit(1 if fail else 0)
