#!/bin/bash
# After the six Test jobs exit, measure the frozen final playbook on the 25 Train questions
# (the ACE toolkit's final measurement on benchmark_id).
while pgrep -f "[j]ob-name test-" >/dev/null; do sleep 30; done
cd ~/work-172/hle-diamond
export PYTHONPATH=$HOME/work-172/penguin-benchmark-adapter/agents PATH=$HOME/work-136/bin:$PATH
harbor run -c ~/work-172/job-step.yaml -p generated/train/tasks -n 10 --job-name train-ace-final -y \
  --extra-docker-compose $PYTHONPATH/shared-network.yaml \
  --ak agent_state_tar=$HOME/work-172/states/ace-final-v33.agent-state.tar.gz > ~/work-172/logs/train-ace-final.txt 2>&1
