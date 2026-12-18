#!/bin/bash
# Which reasoning_effort does PenguinHarness 0.2.23 send to an openai-chat model on a custom
# endpoint? One task with --thinking max, first with a model entry that has no thinking_levels
# (as in the #172 runs), then with thinking_levels listed. A local proxy (param_probe_proxy.py)
# logs the request parameters (never messages or headers) and forwards to Step Plan.
set -u
W=~/work-173; R=$W/roots/pp; LOG=$W/withhold-probe.log
export PATH=$HOME/work-136/node/bin:$PATH
P=~/work-172/penguin/node_modules/.bin/penguin
CFG=$R/projects/default_project/.project_config.toml
: > $LOG
python3 $W/tools/param_probe_proxy.py 7691 $LOG > /dev/null 2>&1 < /dev/null &
PROXY=$!
set_levels() {   # $1 = with | without
  python3 - "$CFG" "$1" <<'EOF'
import sys, re
p, mode = sys.argv[1], sys.argv[2]
s = open(p).read()
s = re.sub(r'\nthinking_levels = \[[^\]]*\]', '', s)
s = s.replace('base_url = "http://127.0.0.1:7690/v1"', 'base_url = "http://127.0.0.1:7691/v1"')
if mode == "with":
    s = s.replace('base_url = "http://127.0.0.1:7691/v1"', 'base_url = "http://127.0.0.1:7691/v1"\nthinking_levels = ["low", "medium", "high", "xhigh", "max"]', 1)
open(p, "w").write(s)
EOF
}
run_one() {
  $P server stop --root $R > /dev/null 2>&1; sleep 2
  (cd $R && setsid nohup env PENGUIN_HOME=$R $P server --port 7602 > /dev/null 2>&1 < /dev/null &)
  sleep 25
  echo "{\"case\": \"$1\"}" >> $LOG
  mkdir -p $W/ws/pp && cd $W/ws/pp
  PENGUIN_HOME=$R timeout 240 $P run -m "Reply with the single word: ok" --project-id default_project --agent-id default_agent \
    --provider stepfun --model-id step-5 --thinking max --approve deny-all --timeout 180s --json < /dev/null | cut -c1-120
}
set_levels without; run_one "entry without thinking_levels, --thinking max"
set_levels with;    run_one "entry with thinking_levels, --thinking max"
$P server stop --root $R > /dev/null 2>&1
kill $PROXY
cat $LOG
