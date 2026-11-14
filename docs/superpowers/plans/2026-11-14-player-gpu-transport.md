# Player GPU transport repair

User authorizes monitoring until real Player episodes start, directly fixing new infrastructure blockers and publishing fixes to Wzz-D/RoboL2L main. Existing GPU1–7,4workers/GPU,global28,CPU72/memory131072MiB, Astra/high and12x3/four-warmup settings remain binding.

## Root cause and chosen design

Host EGL enumerates NVIDIA GPUs; the same Codex tool filesystem isolation exposes only a software EGL device and NVIDIA-SMI cannot initialize. Exact char-device write grants fail inside the host runtime, while read grants do not expose devices. Changing EGL index0 would hide the problem. Prior ASPIRE gpu_client/gpu_broker demonstrates a transparent compute transport, but hardcodes mutable roots, rewrites workers and lacks this campaign's immutable bindings.

Use a bounded per-phase cap-harness broker outside the model tool filesystem boundary. Player remains unchanged. It can submit only official run/run-batch requests for the frozen task, approved seeds, actual program hash and workspace outputs. Backend invokes the pinned runtime's cap_harness.cli.main with fixed registry/imports/GPU and the existing four-scene phase lease, strips credential environment variables and records idempotent jobs. No shell endpoint, GPU selector or arbitrary environment fields. Broker cleanup completes before phase lease release. AC/V never get this transport.

Generate a hash-locked transparent cap-harness launcher in new isolated runtimes. With a phase transport environment it submits approved simulation calls; otherwise it executes the same native CLI for verification/metadata. Preserve launcher identity in isolation/startup locks. Add a frozen compute contract to actual Player/guided host requests, sourced from BranchStore campaign/task, never model text. Keep all57 protected Player/AC/V files unchanged. Preserve failed compat-v3 v00 as infrastructure failure; do not count it as a completed learning iteration or mutate its records. Prepare a fresh compatible run after real GPU smoke verification.

## Interfaces

- task_generator.player_compute.PlayerComputeBroker(request, environment, audit): start() returns transport environment mapping; receipt is non-secret transport binding/audit metadata; close() stops/reaps all owned backend jobs. Context manager supported. request fields: work,runtime_root,registry,gpu,owner_fd,resource_admission/resource_reservation,import_binding,compute_contract.
- compute_contract: benchmark,suite,task_id,dev_seeds,unseen_seeds,seed_workers. Actual phase admission identifies baseline/guided and fixed GPU worker capacity.
- runtime_plugins.player_compute_client.main(argv=None): official CLI entry. Uses TG_PLAYER_HARNESS_TRANSPORT only for run/run-batch. Retries only the same submission ID, polls results, returns backend exit status/stdout. Other commands retain native CLI. No changes to Player arguments, model prompts or version budgets.

## Tasks

- [x] Task1: broker/client tests first (wrong task/GPU/workers/seeds/path/flags, unrecorded batch, changed program, bad AST, repeated submission, unknown restart, busy phase, cleanup); implement broker/client and verify stdlib tests with a fake native CLI. Agent owns new broker/client files and their dedicated tests only.
- [x] Task2: launcher/startup identity, host/runner frozen compute contract and phase-only broker integration; test unchanged fake hosts, transport manifest binding, no AC/V transport, same four-worker reservation, cleanup. Parent owns existing integration files and integration tests.
- [ ] Independent review, full offline suite (compare4 baseline missing-fixture errors), actual same-tool-sandbox GPU smoke using a previously qualified task and isolated diagnostic outputs; confirm real NVIDIA renderer/episode artifacts, not software fallback.
- [ ] Publish verified repair to main, freeze independent new run, launch same12x3 config and monitor until genuine Player episode execution. Save runtime/provider/Player execution evidence.

Review focus: transport cannot become arbitrary host command execution; official program validator remains mandatory; paths and task/seeds/workers are pinned; output symlinks and --flag=value cannot escape; network retries do not duplicate GPU batches; owned descendants cannot outlive the charged lease; generated-suite/native import identity remains unchanged; no failure or prior program is silently promoted into a fresh baseline.

## Verified implementation details

The native backend uses a pinned bwrap binary, an explicit system-library/SDK/bundle read closure, the assigned NVIDIA/DRM device nodes, dropped capabilities and a private /dev. GPU UUID and in-namespace EGL card mapping are probed before host launch; GPU0 is absent. The phase lease FD stays held by bwrap. Intermediate Python interpreter links are included without mounting an entire source or artifact root. The program snapshot is read-only at its original path, preserving native argv and all artifact bytes.

Player tools get only their assigned work directory writable. Runtime and main source files remain read-only. Before the default official lint check, copied harness hashes, launcher and frozen outer source are revalidated. The broker is closed before the host releases the phase reservation. AC/V do not receive the transport.

Infrastructure smoke:15 distinct seeds on4 workers, all15 program_ok=true, real reset/camera artifacts and gripper actions, no missing seeds/program errors. This diagnostic has no learning status and is never promoted to a branch.

## Live-run follow-up and recovery

The first real host attempt exposed two additional infrastructure defects before any Player item, program or episode: ignoring the host-generated private configuration lost the actual model provider; and sampling a60-second capacity snapshot before expensive handed-off-task evidence verification let it expire. Preserve the private provider config while retaining explicit permission overrides. Sample live capacity after feedback/Meta I/O. Each host adapter's immutable child hash now selects a separate audit namespace, preserving previous failed intents in place.

Resume the same campaign with a new frozen outer version. The native runtime/proofs, compiled tasks, selected seeds, proposal records, settings and model contract stay fixed. Back up journals and launch files, record the exact four-file outer diff, the failed host exit and absence of any Player work, and publish a truthful resume check with current store counts. Keep uncertainty about any upstream timed-out request explicit; the new attempt does not reuse its request or erase its evidence. Launch only the outer parent without site bootstrap so it can select the new orchestration version while native children retain their verified runtime startup.

## Tool-boundary compatibility

A real Player probe exposed official `--max-steps1000` rejection and robosuite's hardcoded `/tmp/robosuite.log` startup write. Accept only integer step limits1..1000 without changing task/seed/worker bindings. Player's tool profile permits the standard `/tmp` directory as well as its workspace; runtime/main/audits stay read-only. The installed filesystem engine panics on individual-file write grants, verified with an isolated regular-file probe. Keep operator scripts, bundles and executable control artifacts under the private campaign directory, outside `/tmp`.

Load compute control from the host adapter's own verified frozen manifest while retaining the original native SDK/startup proof. Record the control file's path/hash. Dependencies currently still imported from the native package are unchanged; changing those later also requires an explicit host-version binding.

End-to-end check through `codex sandbox` (same filesystem/network boundary as Player tools):15 seeds,4 workers, official step option1000, all program_ok, real gripper steps. Independent diagnostic output/ledger only; no baseline evidence is fabricated or promoted.
