"""One-off: write OUT/samples/06.json for sample 6, whose Reflect, Curate and Publish steps had
finished (v7) when the controller was stopped to change its rule for budget-exhausted cells.

Sample 6: gen run1 timed out (adopted, incorrect); the reflection tagged no rule; the curation
added r-0006 and r-0007 (published v7); obs run1 stopped at the 100-turn cap (incorrect under the
new rule); obs run2, launched by the old rule as a retry, was stopped by the operator before it
finished and is recorded as discarded.
"""
import json

from ace_lib import JOBS, OUT, job_trials, trial_record
from ace_train import adopt, timeout_to_incorrect

gen = adopt(6, "gen")
obs = timeout_to_incorrect(trial_record(job_trials(JOBS / "ace-s06-obs-66fc550f-r1")[0]))
obs.update({"job": "ace-s06-obs-66fc550f-r1", "label": "obs", "run": 1, "state_version": 7})
refl = json.loads((OUT / "roles" / "s06-reflection.json").read_text())
sample = {
    "sample": 6, "case": "HLE-66fc550fd90ebe461bfd0c94", "version_before": 6,
    "cells": [gen, obs, {"job": "ace-s06-gen-66fc550f-r2", "label": "gen", "discarded": "retry under the first rule, stopped when timeouts became incorrect executions"},
              {"job": "ace-s06-obs-66fc550f-r2", "label": "obs", "discarded": "retry under the first rule, stopped when turn-cap stops became incorrect executions"}],
    "generate": {"reward": gen["reward"], "version": 6, "note": gen.get("training_note")},
    "tags": refl["bullet_tags"], "version_after_tags": 6,
    "added": ["r-0006", "r-0007"], "dropped": [], "version_after_curation": 7,
    "observe": {"reward": obs["reward"], "version": 7, "note": obs.get("training_note")},
    "closed_by": "close_sample6.py",
}
assert gen["class"] == "timeout_incorrect" and obs["class"] == "timeout_incorrect", (gen["class"], obs["class"])
(OUT / "samples" / "06.json").write_text(json.dumps(sample, ensure_ascii=False, indent=1))
print("sample 6 closed")
