"""Initialize the ACE Target (references/initialization.md of ace-rsi-toolkit 0.2.19-rc.2).

The Target is a fresh copy of the stock PenguinHarness 0.2.23 default_agent State, created for
this experiment, so it is initialized in place at version 1. Only the ace-playbook Skill and one
reader line in AGENTS.md are added; nothing else changes.
"""
import datetime as dt
import shutil
import sys

import yaml

from ace_lib import OUT, PLAYBOOK, RUN, STATE, TARGET, WORK, sha256, snapshot, state_version, utc

STOCK = WORK / "stock-home" / "projects" / "default_project" / "agents" / "default_agent" / "agent_state"
READER = ("Before your first substantive action on any task, read `skills/ace-playbook/SKILL.md` and "
          "`skills/ace-playbook/rules.yaml` in your Agent State in full, and follow that Skill.")
SKILL = """---
name: ace-playbook
description: Playbook of rules learned from earlier tasks - read it in full before your first substantive action on a task.
version: {version}
---

# Playbook

`rules.yaml` beside this file holds rules learned from earlier tasks. Each entry has an `id`, a `section`, the rule's `content`, and `helpful` / `harmful` counts of how often it helped or hurt before. Read the whole file before your first substantive action. Apply the entries that fit the current task, weigh them by their counts, and check them against the task's own evidence; where none fits, solve the task as you normally would. Keep the output the task asks for.

Before you finish, write the ids of the entries you applied, comma-separated, or `none`, as the only line of `ace-rules-used.txt` in this Session's scratchpad. Never change this Skill, `rules.yaml` or anything else in your Agent State.
"""


def main():
    if PLAYBOOK.exists():
        sys.exit("PLAYBOOK exists: resume instead of reinitializing")
    if TARGET.exists():
        sys.exit("TARGET exists")
    TARGET.mkdir(parents=True)
    shutil.copytree(STOCK, STATE, symlinks=True)
    (STATE / ".vault.toml").unlink(missing_ok=True)
    assert state_version() == 1
    PLAYBOOK.mkdir(parents=True)
    (PLAYBOOK / "SKILL.md").write_text(SKILL.format(version=dt.date.today().strftime("%Y.%m.%d") + ".1"))
    (PLAYBOOK / "rules.yaml").write_text("entries: []\n")
    agents = STATE / "AGENTS.md"
    cur = agents.read_text() if agents.exists() else ""
    agents.write_text(cur.rstrip("\n") + "\n\n" + READER + "\n" if cur.strip() else READER + "\n")
    # verify
    fm = (PLAYBOOK / "SKILL.md").read_text().split("---")[1]
    assert yaml.safe_load(fm)["name"] == "ace-playbook"
    assert yaml.safe_load((PLAYBOOK / "rules.yaml").read_text()) == {"entries": []}
    assert agents.read_text().count(READER) == 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "playbook").mkdir(exist_ok=True)
    (OUT / "roles").mkdir(exist_ok=True)
    snap = snapshot(1)
    files = {str(p.relative_to(STATE)): sha256(p) for p in sorted(STATE.rglob("*"))
             if p.is_file() and p.name != ".vault.toml"}
    exp = {
        "method": "ACE",
        "paper": "Agentic Context Engineering: Evolving Contexts for Self-Improving Language Models",
        "arxiv_url": "https://arxiv.org/abs/2510.04618",
        "github_url": "https://github.com/ace-agent/ace",
        "source_revision": "82709de050e1db6e6ef2f07bcb0393560b94992a",
        "toolkit": "@penguinharness/ace-rsi-toolkit@0.2.19-rc.2",
        "settings": {"num_epochs": 1, "max_num_rounds": 3, "curator_frequency": 1,
                     "playbook_token_budget": 80000, "use_bulletpoint_analyzer": False, "correct": "score = 100"},
        "test_agent_id": "default_agent (fresh copy of the stock 0.2.23 State, created for this experiment)",
        "benchmark_id": "hle-diamond-reasoning-50-train",
        "test_benchmark_id": "hle-diamond-reasoning-50-test (measured only after the freeze, outside this controller)",
        "runs": 1,
        "runtime": {"provider": "stepfun", "model_id": "step-5", "thinking_level": "max"},
        "roles_model": {"provider": "stepfun (Step Plan)", "model_id": "step-5", "reasoning_effort": "max"},
        "created": utc(),
        "h1": {"version": 1, "snapshot_sha256": snap, "sha256": files,
               "init_files": {k: files[k] for k in ("system_config.yaml", "AGENTS.md",
                                                    "skills/ace-playbook/SKILL.md", "skills/ace-playbook/rules.yaml")}},
        "dimensions": {"artifact": "playbook of itemized rules", "source": "the Target's own training executions",
                       "feedback": "Rubric score and correctness", "updater": "Reflector and Curator, merged deterministically",
                       "frequency": "every curator_frequency samples", "topology": "sequential, one Target",
                       "selection": "none, the final playbook is kept", "mode": "offline", "scope": "the ace-playbook Skill"},
        "adaptations": [],
    }
    (OUT / "experiment.yaml").write_text(yaml.safe_dump(exp, sort_keys=False, allow_unicode=True, width=1000))
    (OUT / "playbook" / "v1.yaml").write_text((PLAYBOOK / "rules.yaml").read_text())
    print("initialized H1 v1", snap)


if __name__ == "__main__":
    main()
