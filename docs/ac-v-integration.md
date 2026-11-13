# AC/V integration onto collaborator main

Base: `47d2ec67cd5894dd7a62f9fa2813f0accafb601b` (main, including TG PR #5 and Player PRs #3/#4).
The integration branch is `codex/integrate-ac-v`; main is not updated directly.

## Scope

The revised sixth AC prompt teaches transferable learning methods, draws on successful decisions and failure recovery, investigates original evidence on demand, and formats concise strategic/tactical guidance. The original sixth and seventh prompts remain available.

`agent-v1` reviews actual outcomes, efficiency and learning behavior. The coordinator enforces first-solve iterations no greater than baseline and no unseen success regression. Counts up to three are sufficient on the iteration dimension but do not automatically establish benefit. V cannot edit guidance or admit entries; AC revises, and the coordinator validates and admits. `INSUFFICIENT` remains pending. Fixed-round selection is made by the final V review among accepted candidates. Versionless historical branches retain the legacy verifier.

Full task archives use streamed copy and hashes. The evidence index covers programs, probes, per-seed results, traces, payloads, images, depth and videos when recorded. External host transcripts must be exported into the task directory before indexing. Missing records are not invented. Frozen past runs and manifests are not rewritten.

Prompt review: [AC English and Chinese](ac-prompt-v6-revised-review.zh-CN.md), [V English](../acv/verifier-agent.md), [V Chinese explanation](verifier-agent.zh-CN.md).

## Necessary TG integration changes

| File | Why it must change |
| --- | --- |
| `task_generator/training_runner.py` | Dispatch the new `verifier` phase, pass public evidence access, and submit the final JSON through `BranchStore.submit_verdict`. Return pending after insufficient evidence, including on retry. Replace the fixed 48 count with exact source inventory coverage plus existing hash checks. |
| `task_generator/training_host_child.py` | AC/V evidence contracts must not become writable `--add-dir` grants. Use a separate analysis workspace and an explicit read-only-input permission profile; record and bind the contract in host receipts. Player and legacy AC launches retain their existing path. |
| `task_generator/original_main_sources.json` | Refresh changed AC/V hashes and cover the new modules/prompts plus upstream `player/session_scan.py`. There are now 56 protected files. Frozen historical copies are untouched. |
| `pyproject.toml` | Include `verifier-agent.md`, `revision-agent.md` and the source inventory in package data, preserving existing TG packages, scripts and dependencies. |
| `acv/loop.py` | V prior-round requests expose only public review records, excluding runtime/family staging details. |

No changes to Player source/prompts, TG generation, environment verification, proposer, delivery, scheduler or feedback schema. V continues to provide the legacy metric fields consumed by TG. No changes from `feat/public-artifact-boundary`; no `examples/`, `projects/` or `Log/` files are included.

## Host contract

The existing host still owns provider configuration, frozen model/effort, event capture and final-answer persistence. New AC/V sessions return JSON as their final answer; the coordinator submits it. Only the analysis directory is writable by model tools. The host writes its own audit/final files outside that sandbox. Review inputs and the library stay read-only, and robot/orchestration tools are not attached through inherited MCP configuration. Public prompts exclude private TG references and prohibit reading native assets, Oracle or unrelated runs; the filesystem profile is a write boundary, not a selective read confidentiality boundary.

The review adapter requires a Codex host with `--ignore-user-config` and named permission profiles. It preserves explicit provider/model options, strips inherited write/approval grants and profiles, then selects a profile with root read access, one absolute scratch write path, network off and no approval escalation. Older incompatible hosts must be upgraded before dispatching new AC/V sessions; there is no unsandboxed fallback. The [official permission reference](https://learn.chatgpt.com/docs/permissions) describes these settings. A local offline sandbox probe verified evidence reads and scratch writes succeed while evidence modification fails. No real provider session was run.

`INSUFFICIENT` exits with `phase=verifier`; rerunning the training runner does not launch another reviewer. After investigating missing evidence, the coordinator may submit a properly bound response with `acv loop submit-verdict`. Changed frozen inputs are rejected. No automatic experiment or budget extension is introduced.

## Validation

Environment: `/home/solution/ASPIRE/.venv-libero/bin/python`, Python 3.12; fake Player harness and host fixtures, no model calls or new simulation acceptance runs.

- Upstream baseline: 290 relevant tests, 288 passed / 2 skipped; upstream outer suite: 217 tests, 216 passed / 1 skipped.
- Integrated Player/AC/V: 300 tests passed, including round constraints, exhaustion, probe/ablation accounting, missing costs, archive tampering, Markdown forwarding, fixed-round selection and frozen legacy branches.
- Integrated outer suite: 226 tests, 225 passed / 1 historical-evidence skip; includes new reviewer dispatch, coordinator admission, insufficient-evidence exit/retry, read-only argv/receipts, private-context filtering, source inventory tampering and unchanged TG metric projection.
- Generator suite: 721 tests, 715 passed / 2 skipped / 4 errors due to undistributed local inputs. The same four errors reproduce on unmodified main: missing `.superpowers/sdd/execution-plan/source-cache/threading/needle.py` and `.test-temp/prepare-source-interior-init.py`. These tests and gates were not weakened or rewritten.
- Existing frozen delivery / loop handoff and source-preflight launcher checks pass. Installation wheel builds offline; AC/V prompt and revision bytes, source inventory, and existing TG CLI entry point are present.
- Real provider dispatch, native simulation acceptance and external unpublished source evidence were not exercised. Offline fixture tests establish orchestration behavior, not measured guidance effectiveness or robot performance.

Reproduce the unit groups with `python -m unittest discover -s tests/outer -t . -v`, `python -m unittest discover -s tests/generator -t . -v`, and `python -m unittest tests.integration.test_loop_handoff tests.generator.test_frozen_delivery -v`. Run top-level `tests/test_*.py` as a separate suite; do not run native integration acceptance tests for this merge check.

## Local migration allowlist

The original local changes were backed up before branching, including a binary diff and per-file hashes, under `/tmp/robol2l-ac-v-backup-20261113/`. The feature commit contains exactly these 27 migrated files:

```text
README.md
acv/README.md
acv/campaign.py
acv/cli.py
acv/evidence.py
acv/loop.py
acv/outer.py
acv/player_adapter.py
acv/prompts/06-purposeful-interaction-revised.md
acv/prompts/07-evidence-led-coaching.md
acv/review.py
acv/revision-agent.md
acv/revision.md
acv/v_metrics.py
acv/verifier-agent.md
dashboards/1105-loop.html
docs/1105-loop.md
docs/ac-prompt-v6-revised-review.zh-CN.md
docs/verifier-agent.zh-CN.md
tests/test_acv_campaign.py
tests/test_acv_evidence.py
tests/test_agent_verifier_loop.py
tests/test_branch_loop.py
tests/test_loop_player_integration.py
tests/test_meta_loop.py
tests/test_v_metrics.py
tests/test_v_review.py
```

The separate integration commit contains only the necessary adapters, packaging/inventory changes, their regression tests and this review record.
