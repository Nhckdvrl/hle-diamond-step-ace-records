"""Network audit of solver traces: every URL / host the Agent's tool calls reach for, per trial.

Counts tool calls whose arguments contain an http(s) URL or a network client (curl, wget,
urllib, requests, httpx, pip install, apt). The model API host is reached by PenguinHarness
itself, not through tool calls, so it never appears here.

    python audit... <job> [<job> ...]   (prints a table; writes jobs/<job>.web-audit.json)
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

JOBS = Path.home() / "work-172" / "jobs"
URL = re.compile(r"https?://([A-Za-z0-9.-]+)")
CLIENT = re.compile(r"\b(curl|wget|urllib|requests\.get|httpx|pip3? install|apt(-get)? install|git clone)\b")


def audit_trial(trial):
    calls, hosts, clients = 0, Counter(), Counter()
    for tr in sorted((trial / "agent" / "penguin" / "traces").rglob("*.jsonl")):
        for line in open(tr):
            row = json.loads(line)
            p = row.get("payload") or {}
            if row.get("type") == "model_msg" and p.get("type") == "tool_call":
                args = p.get("arguments") or ""
                h = URL.findall(args)
                c = CLIENT.findall(args)
                if h or c:
                    calls += 1
                    hosts.update(x.lower() for x in h)
                    clients.update(x[0] for x in c)
    return {"trial": trial.name, "net_calls": calls, "hosts": dict(hosts), "clients": dict(clients)}


def main():
    for job in sys.argv[1:]:
        rows = [audit_trial(t) for t in sorted((JOBS / job).glob("HLE-*")) if (t / "agent").exists()]
        (JOBS / f"{job}.web-audit.json").write_text(json.dumps(rows, indent=1))
        n = sum(1 for r in rows if r["net_calls"])
        allhosts = Counter()
        for r in rows:
            allhosts.update(r["hosts"])
        print(f"{job}: {n}/{len(rows)} trials made network-looking tool calls; hosts {dict(allhosts.most_common(15))}")
        for r in rows:
            if r["net_calls"]:
                print("  ", r["trial"][4:16], r["net_calls"], r["hosts"], r["clients"])


if __name__ == "__main__":
    main()
