"""Per-trial records of Harbor jobs: class (scored / execution_failure / grading_error), reward,
tokens, cost and time. Writes jobs/<job>.records.json and prints one line per job."""
import json
import sys
from collections import Counter

sys.path.insert(0, str(__import__("pathlib").Path.home() / "work-172" / "ace-ctl"))
from ace_lib import JOBS, job_trials, trial_record  # noqa: E402

for job in sys.argv[1:]:
    recs = [trial_record(t) for t in job_trials(JOBS / job)]
    c = Counter(r["class"] for r in recs)
    ok = [r for r in recs if r["class"] == "scored"]
    cost = sum(r["cost_usd"] or 0 for r in recs)
    out = sum(r["n_output_tokens"] or 0 for r in recs)
    timeouts = sum(1 for r in recs if r["timed_out"])
    print(f"{job}: {len(recs)} finished {dict(c)} correct {sum(r['reward'] for r in ok):.0f}/{len(ok)} "
          f"cost ${cost:.3f} output {out / 1e6:.2f}M timeouts {timeouts}")
    (JOBS / f"{job}.records.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1))
