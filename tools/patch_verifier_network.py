"""Attach each generated task's separate verifier container to the pre-created bridge network
`penguin-bench` (10.233.0.0/16), as the adapter's shared-network.yaml does for the solver.

Reason: Docker's default address pools on this shared host are used up by other projects, so a
per-trial verifier network often cannot be created ("all predefined address pools have been fully
subnetted"). Only the network attachment changes; the grader, its inputs and its mounts do not.

    python3 patch_verifier_network.py <hle-diamond checkout>
"""
import sys
from pathlib import Path

OLD = """services:
  main:
    volumes:
      - "${CONTEXT_DIR}:/tests:ro"
"""
NEW = OLD + """    networks:
      - penguin-bench
networks:
  penguin-bench:
    external: true
"""

for split in ("train", "test"):
    tasks_dir = Path(sys.argv[1]) / "generated" / split / "tasks"
    if not tasks_dir.is_dir():  # only the splits that were generated
        continue
    for task in sorted(tasks_dir.iterdir()):
        f = task / "tests" / "docker-compose.yaml"
        text = f.read_text()
        if text == NEW:
            continue
        assert text == OLD, f
        f.write_text(NEW)
print("patched")
