# Desktop-PokemonPet local OpenCode benchmark

**Result: 0/5 local workers met acceptance.** The preserved cloud reference
passed the identical gates, 11/11. The strongest local result was
`ollama/devstral-small-2:24b`: 5/11 initially and 4/11 after correction. That
result is not deployable and is sensitive to a benchmark-tooling limitation.

| Rank | Runtime model | Initial → final tests passed | Final exits: syntax / HAT verify / unittest / actual CLI | Final wall | GPU/CPU offload | Recorded tokens: input / output | Outcome |
|---:|---|---|---|---:|---|---:|---|
| Reference | `openai/gpt-6.2-sol` | — → 11/11 | 0 / 0 / 0 / 0 | 7:22 historical | Not available | 149,488 / 21,340 historical | Exact CLI output; passed |
| 1 | `ollama/devstral-small-2:24b` | 5/11 → 4/11 | 0 / 1 / 1 / 0 | 9:52 | 85% GPU / 15% CPU | 1,073,554 / 4,265 partial | Printed `13` instead of the required sentence; correction timed out |
| 2 | `ollama/qwen3:14b` | 0/11 → 2/11 | 0 / 1 / 1 / 1 | 9:54 | 100% GPU reported | 111,642 / 8,251 partial | Parsed flag and conflicts, but had no checker or early dispatch; correction timed out |
| 3 | `ollama/qwen3.5:9b` | 0/11 → 1/11 | 0 / 1 / 1 / 1 | 4:03 | 100% GPU reported | 420,062 / 4,809 | Added the flag only; both attempts ended on output limits |
| 4 | `ollama/gemma4:12b` | 0/11 → 0/11 | 0 / 1 / 1 / 2 | 4:35 | 100% of reported bytes on GPU | 177,158 / 5,541 | No source edit; first attempt hit the output limit |
| 5 | `ollama/gpt-oss:20b` | Import error → import error | 1 / 1 / 1 / 1 | 4:28 | 100% GPU reported | 390,044 / 7,021 | Syntax error after both attempts; no acceptance case ran |

Local wall time includes both attempts and independent gates; every local
worker received one correction using its actual gate errors. The two
timeouts were killed before ten minutes. The cloud timing is the original
reported 7:22, not a rerun or a budget-matched model trial; the archived
metrics separately show 419.574 s to verification and 449.591 s to metrics
capture. They also report 8,712 reasoning tokens and 2,313,216 cache-read
tokens in separate fields. Local token counts are summed from Ollama chat
usage; they include re-sent prompts and do not use the same accounting as
the cloud metrics. Qwen3 14B had usage on 10/12 requests and Devstral on
76/77. Offload is `size_vram / size` from Ollama `/api/ps`, not a CPU/GPU
utilization measure. Gemma's reported allocation was 1,158,298,991 bytes,
not its on-disk size. All five returned the requested model from the local
provider; the reported context was 16,384 for each.

## Changes, regressions and tool reliability

- Four locals changed only `main.py`. Gemma changed nothing and failed
  HAT's required-edit check. All 13 assets and the exact acceptance test
  file were unchanged in all workspaces; no validation command changed
  source. GPT-OSS reported one synthetic unittest import error, which was
  not counted as an acceptance test.
- The cloud and production checkout printed `All 13 bundled assets are
  valid.` from an unrelated cwd with no display or state creation.
  Qwen3 14B and Qwen3.5 9B fell through to GTK and created isolated PID
  state. The HAT CLI wrapper flagged those runs with exit 91; the actual
  child process exited 1 in `smoke-results.json`. Devstral returned 0 but
  printed the wrong output; it also failed to handle corrupt or truncated
  inputs reliably. Gemma left `--check-assets` unrecognized.
- Separate headless smoke checks confirmed original `--help`, both
  `--stop` forms, and invalid choice remained functional for the cloud and
  all locals except GPT-OSS, whose syntax error blocked them. The full suite's
  combined legacy test also requires the new flag in help. Desktop overlay
  rendering and live start/stop were not exercised.
- Devstral's correction retried `glob` 66 times and also had four denied
  shell calls across both attempts. Qwen3 14B had six edit failures and one
  shell denial. Qwen3.5 9B had six shell denials, two nonexistent-file reads
  and two terminal output-limit errors. Gemma had one missing search
  executable error, one shell denial, and one terminal output-limit error.
  GPT-OSS had six missing-search-executable failures, four ambiguous edits,
  three nonexistent `search` calls and one malformed `grep` call. Both of
  GPT-OSS's OpenCode processes exited 0 despite the invalid source.
- **Harness confound:** The installed OpenCode ripgrep binary was in the
  host cache, which was not present inside the isolated worker. `glob` and
  `grep` therefore failed across models that used them. Shell commands
  outside the prompt's exact allowlist were denied (notably invented pytest
  and discovery commands). This makes tool-reliability rankings provisional,
  especially for Devstral. The independent unittest checks did not rely on
  ripgrep and all were applied unchanged. There were no extra model attempts.
  Before a future benchmark, preflight `read`, `edit`, `grep`, `glob`, and
  optional validation in a disposable sandbox; mount only the existing
  ripgrep binary, not the host cache.
- The previous hybrid GPT-OSS run took 2,346.495 s (~39:06) with no
  acceptance tests executed. The precise prompt and budget made this run
  cheaper to evaluate and stop, but did not make GPT-OSS correct.

## Workflow recommendation

| Role | Recommendation |
|---|---|
| Primary Developer | GPT-6.2 Sol for repository-level changes, with independent HAT gates. |
| Alternative Developer | Devstral is the first *candidate to re-evaluate* on exact, small edits after tool preflight; no local model is qualified for unattended edits. |
| Debugger | GPT-6.2 Sol for fixes; pilot Qwen3 14B on read-only analysis of specific failures. |
| Tester | Run tests, CLI checks and test counting deterministically with HAT. Use GPT-6.2 Sol to author tests when model assistance is needed. |
| Explorer | Use deterministic search first; pilot Qwen3 14B with read-only tools and a bounded scope, separately from coding. |
| Documentation | GPT-6.2 Sol for now. Documentation quality was not measured; no local documentation model was validated. |

Use **direct cloud implementation** for repository changes. Precisely
specified local edits are an experiment, not a replacement for the cloud
workflow on this evidence; autonomous local implementation is not
recommended. These are single-task results, not general role qualification
or estimates of production success rates. No routing was changed.

## Evidence index

- `environment.json`, `a8963de.tar`, `original-before.json`, `spec.txt`:
  original commit, pinned input and exact prompt. The worker filesystem
  included only its own checkout, isolated Home, runtime and a filtered
  loopback relay for its assigned Ollama model; no reference or peer
  workspace was mounted. Each started with byte-identical source from
  `a8963de` plus `tests/test_check_assets.py` from the cloud checkout.
- `cloud/workspace/`, `cloud/historical-*.json`, `cloud/recheck-result.json`:
  preserved implementation, test suite, historical HAT results, and
  independently rerun control. `cloud/result.json` is the retained failed
  sandbox setup probe, not a failure of the cloud implementation.
- `*/result.json`, `*-verify.json`, `*-syntax.json`, `*-cli.json`,
  `*-events.jsonl`, `provider.jsonl`, `offload.jsonl`, `*-source.diff` and
  `correction-prompt.txt`: per-worker evidence. `sequence.log` and the
  preflight-history directories retain the failed model-discovery CLI
  probe; no inference was dispatched by that probe. `sequence-recheck.log`
  records the actual run in requested order.
- `actual-state.json`, `smoke-results.json`, `final-production-compare.json`:
  production remained on `a8963de` with the existing modified `main.py` and
  untracked `tests/`. The production PID directory existed with no PID
  records. HAT found no production file changes outside the new evidence
  directory. The harness syntax gate and production comparison exited 0.
