# Thinking level actually used in the #172 runs

**Finding.** The solver runs of both arms asked PenguinHarness for `--thinking max`, but no `reasoning_effort` reached Step:
- PenguinHarness 0.2.23 withholds the thinking level from an `openai-chat` model on a custom endpoint unless the model entry lists at least two `thinking_levels` (`withholdsThinking` in `@prismshadow/penguin-core`).
- The step-5 entry used in #172 listed none, and the shared adapter copies the entry into each task container unchanged.

So both arms ran at Step-5's server-side default, identically. The ACE Reflector and Curator calls are not affected: they called Step Plan directly with an explicit `reasoning_effort: max`.

## 1. The parameter is withheld (`withhold_probe.sh`, `withhold-probe.log`)
- One PenguinHarness 0.2.23 task with `--thinking max`, through a local proxy (`param_probe_proxy.py`). The proxy logs the request parameters only (never messages or headers) and forwards the request to Step Plan.
- Results:

  | step-5 entry | `reasoning_effort` in the answer request |
  |---|---|
  | without `thinking_levels` (as in #172) | `null` (not sent) |
  | with `thinking_levels = ["low","medium","high","xhigh","max"]` | `"max"` |

- The 300-token request in the log is PenguinHarness's automatic session title.

## 2. Step-5's default behaves like `max` (`effort_default_probe.py`, `effort-probe-hard-n10.txt`)
- Method:
  - one combinatorics prompt (in the script);
  - 10 direct Step Plan calls per setting (run as `python3 effort_default_probe.py 10`; settings: no `reasoning_effort`, `high`, `xhigh`, `max`; 8 calls in parallel);
  - compared by reasoning tokens.

| Setting | Median reasoning tokens | Range (10 calls) |
|---|---|---|
| not sent (the #172 condition) | 3916 | 2608 to 7395 |
| `max` | 3958 | 2803 to 6862 |
| `xhigh` | 2792 | 2269 to 4222 |
| `high` | 2144 | 1438 to 4261 |

- The unset and `max` distributions overlap almost completely and both sit above `xhigh` and `high`. The MMSP model registry also notes `max` as step-5's default on another provider.

## Limits
- This is a statistical inference from reasoning length: one prompt, 10 calls per setting. It is not a server-side log of the effective level.
- The withholding probe ran PenguinHarness on the host. The #172 trials ran the same PenguinHarness build inside Harbor containers, with the same model entry copied in by the adapter.
- The docstring of `effort_default_probe.py` lists six settings; the recorded run used the four above, as the `jobs` line in the script shows.
