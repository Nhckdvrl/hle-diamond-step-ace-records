"""Regrade the saved answers of grading_error trials (hle-diamond README, "Grading and reporting":
a grading_error is regraded from the saved answer without rerunning the solver; the original
failure is kept). The task's own grade.py, reference and judge configuration are used, on the host;
the result goes to <trial>/regrade/, and verifier/ is left as it was.

    regrade.py <job> [<job> ...]
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "work-172" / "ace-ctl"))
from ace_lib import HLE, JOBS, job_trials, trial_record  # noqa: E402

for job in sys.argv[1:]:
    split = "test" if job.startswith("test-") else "train"
    for t in job_trials(JOBS / job):
        rec = trial_record(t)
        if rec["class"] != "grading_error" or (t / "regrade" / "grading.json").exists():
            continue
        task = HLE / "generated" / split / "tasks" / rec["task"]
        out = t / "regrade"
        out.mkdir(exist_ok=True)
        subprocess.run([sys.executable, str(task / "tests" / "grade.py"),
                        "--reference", str(task / "tests" / "reference.json"),
                        "--answer", str(t / "verifier" / "answer.txt"),
                        "--judge-config", str(task / "tests" / "judge.json"),
                        "--output", str(out)], check=False)
        print(job, t.name, (out / "grading.json").read_text().replace("\n", " ")[:200])
