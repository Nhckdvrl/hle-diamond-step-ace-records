#!/bin/bash
# Test phase of #172: the stock Baseline and the frozen ACE state, 3 attempts each, on the 25 Test
# questions. Six independent Harbor jobs started together, so both arms share the same load and the
# same Step Plan concurrency (2 trials per job, 12 in all). Every job writes its own directory.
#
#   run_test.sh <frozen ACE agent-state tar.gz>
set -eu
FROZEN="$1"
cd ~/work-172/hle-diamond
export PYTHONPATH=$HOME/work-172/penguin-benchmark-adapter/agents PATH=$HOME/work-136/bin:$PATH
NET=$PYTHONPATH/shared-network.yaml
for k in 1 2 3; do
  setsid nohup harbor run -c ~/work-172/job-step.yaml -p generated/test/tasks -n 2 \
    --job-name test-base-stock-$k -y --extra-docker-compose "$NET" \
    > ~/work-172/logs/test-base-stock-$k.txt 2>&1 &
  sleep 20
  setsid nohup harbor run -c ~/work-172/job-step.yaml -p generated/test/tasks -n 2 \
    --job-name test-ace-final-$k -y --extra-docker-compose "$NET" \
    --ak agent_state_tar="$FROZEN" \
    > ~/work-172/logs/test-ace-final-$k.txt 2>&1 &
  sleep 20
done
echo "six Test jobs launched $(date -u +%Y-%m-%dT%H:%M:%SZ)"
