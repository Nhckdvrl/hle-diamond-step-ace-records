#!/bin/bash
# Freeze the final ACE playbook: wait for the controller's final.json, then build the frozen Agent State
# archive (contents of agent_state, no .vault.toml / memory / schedule, as the toolkit's worker packs it)
# from the final snapshot, and record the UTC time and SHA-256 values in states/frozen.json.
set -eu
W=~/work-172
while [ ! -f $W/ace-run/out/final.json ]; do sleep 20; done
V=$(python3 -c "import json;print(json.load(open('$W/ace-run/out/final.json'))['final_version'])")
X=$W/states/final-x
rm -rf "$X"; mkdir -p "$X"
tar xzf $W/ace-run/target/snapshots/v$V.tar.gz -C "$X"
OUTTAR=$W/states/ace-final-v$V.agent-state.tar.gz
tar --exclude=./.vault.toml --exclude=./memory --exclude=./schedule -czf "$OUTTAR" -C "$X/agent_state" .
chmod 444 "$OUTTAR"
$W/venv-hle/bin/python - "$V" "$OUTTAR" "$X" "$W" <<'EOF'
import datetime, hashlib, json, sys
v, tar, x, w = sys.argv[1:5]
h = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
d = {"frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
     "state_version": int(v), "state_tar": tar.split("/")[-1], "state_tar_sha256": h(tar),
     "snapshot_sha256": h(f"{w}/ace-run/target/snapshots/v{v}.tar.gz"),
     "rules_yaml_sha256": h(f"{x}/agent_state/skills/ace-playbook/rules.yaml"),
     "skill_md_sha256": h(f"{x}/agent_state/skills/ace-playbook/SKILL.md"),
     "agents_md_sha256": h(f"{x}/agent_state/AGENTS.md")}
import yaml
d["n_rules"] = len(yaml.safe_load(open(f"{x}/agent_state/skills/ace-playbook/rules.yaml"))["entries"])
open(tar.rsplit("/", 1)[0] + "/frozen.json", "w").write(json.dumps(d, indent=1))
print(json.dumps(d, indent=1))
EOF
