# hle-diamond-step-ace-records

Records of community quest [penguin-harness-community#172](https://github.com/Prism-Shadow/penguin-harness-community/issues/172): HLE-Diamond Reasoning-50, Step-5 (`thinking: max`, via Step Plan), comparing stock PenguinHarness 0.2.23 with the frozen [ACE](https://arxiv.org/abs/2510.04618) playbook (`@penguinharness/ace-rsi-toolkit@0.2.19-rc.2`). The pre-registration is [penguin-harness-benchmark#84](https://github.com/Prism-Shadow/penguin-harness-benchmark/issues/84).

社区任务 #172 的实验记录：在 HLE-Diamond Reasoning-50 上，用 Step-5 比较 stock PenguinHarness 和冻结的 ACE playbook。

## What is here and what is not

HLE-Diamond's preparation repository asks to keep raw traces private, and the HLE data card asks not to redistribute the questions. So this public repository carries:

| Path | Content |
|---|---|
| `trials/<job>.jsonl` | One line per trial of every job that was started, including infrastructure failures and discarded runs. Each line has the failure class (`scored`, `execution_failure`, `grading_error`), the verifier's and any regrade's decision, tokens, Agent time, list-price cost, and the network audit of the Agent's tool calls. Answer text and judge explanations are not included. |
| `traces/<job>/<trial>/agent/penguin/traces/` | The Agent's Traces, **with the question withheld**. Every string that quotes the question (40 or more letters and digits in a row) is replaced by a placeholder. The canary sentence is kept. The host's own addresses and name are replaced by `<host>`; visitor addresses that pages fetched through a reader proxy echoed back (captcha pages, search-result URLs) are replaced by `<proxy-ip>`. Every remaining IPv4-looking string is listed with a reason in `tools/ipv4-allowlist.tsv`. Record count, record types, timestamps, token usage and tool calls are otherwise unchanged. See `tools/redact_trace.py`. |
| `raw-sha256.txt` | SHA-256 of every raw trace and every full Reflector/Curator request and reply. The raw files are kept in a private repository and can be shared with reviewers on request. |
| `ace/` | The ACE run: `experiment.yaml` (settings, H1 hashes), `training_order.json`, `progress.log`, every published playbook `playbook/v<k>.yaml` (v1 empty … v33 final, 31 rules), per-sample records `samples/<i>.json`, and the parsed Reflector and Curator outputs `roles/s<i>-reflection.json` and `roles/s<i>-curation.json`. |
| `tools/` | Every script used: the ACE controller, the Test launcher, regrading, analysis, cost accounting, export and redaction, the local adapter patch, and the pinned install-bundle builder. |
| Release `v1` | The Agent State archives `h1-v1.agent-state.tar.gz` and `ace-final-v33.agent-state.tar.gz`, with `SHA256SUMS`. |

## Jobs

| Job(s) | What |
|---|---|
| `smoke-train-66ed5f1e-1` | Single-question smoke test (stock). |
| `train-base-stock-1`, `-2` | First Train baselines. They failed in infrastructure before or around the Agent, so they are not used. In `-1`, Docker address pools were exhausted. In `-2`, the judge endpoint had moved and the server-ready wait was too short. |
| `train-base-stock-3` | Stock Baseline on the 25 Train questions. |
| `train-ace-h1-v1` | ACE H1 (stock state + empty playbook) on Train. |
| `ace-sNN-{gen,obs}-<id>-r<k>` | ACE training cells: the generation and the post-curation observation of sample NN. Retries and stopped cells are kept, and `ace/samples/NN.json` says which cell counted. |
| `train-ace-final` | The frozen final playbook (v33) on Train. |
| `test-base-stock-{1,2,3}`, `test-ace-final-{1,2,3}` | The six Test jobs, started together. |
| `test-base-stock-2-rerun1`, `test-ace-final-1-rerun1` | One rerun each of a Test cell whose Agent never started. The server in the container wrote no API token within 120 s and no request was made. The original trial is kept. |

## Recompute the scores

```bash
python3 tools/recompute_scores.py . --check <penguin-harness-benchmark>/experiments/hle-diamond-reasoning-50
```

This uses only the standard library and `trials/*.jsonl`, and compares the result with the RFC-0002 `summary.yaml` files.

`duration_ms` follows the benchmark README: `agent_execution.finished_at` − `agent_execution.started_at` of each trial, in milliseconds (`agent_finished` − `agent_started` in `trials/*.jsonl`). To check the attempt and summary files:

```bash
python3 tools/recompute_duration.py . <penguin-harness-benchmark>/experiments/hle-diamond-reasoning-50 --check
```

## Licenses

- Scripts in `tools/`: Apache-2.0.
- The ACE toolkit and its upstream ([ace-agent/ace](https://github.com/ace-agent/ace)) are Apache-2.0, as are [hle-diamond](https://github.com/Prism-Shadow/hle-diamond), Harbor and PenguinHarness.
- HLE-Diamond is distributed by CAIS (MIT, with a request not to redistribute the questions). No question text or reference answer file is included here.
