#!/bin/bash
# Wait for the Train baseline job to exit, then measure H1 (v1) on the 25 Train questions.
while pgrep -f "[j]ob-name train-base-stock-3" >/dev/null; do sleep 30; done
cd ~/work-172/hle-diamond
export PYTHONPATH=$HOME/work-172/penguin-benchmark-adapter/agents PATH=$HOME/work-136/bin:$PATH
harbor run -c ~/work-172/job-step.yaml -p generated/train/tasks -n 8 --job-name train-ace-h1-v1 -y \
  --extra-docker-compose $PYTHONPATH/shared-network.yaml \
  --ak agent_state_tar=$HOME/work-172/states/h1-v1.agent-state.tar.gz > ~/work-172/logs/train-ace-h1-v1.txt 2>&1
