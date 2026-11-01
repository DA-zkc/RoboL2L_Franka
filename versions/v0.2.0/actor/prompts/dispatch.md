# Host dispatch contract

Read `input/system.md`, `input/assignment.json`, `input/runner.md`, and `input/api.md` in your assigned workspace. Follow the Actor system prompt. All these inputs are frozen. Your run uses a fresh native Codex Desktop agent with gpt-6-astra / high, and stays in this same agent context throughout learning.

You own learning decisions and code. The host forwards requests to the deterministic Runner and returns receipts; it does not design your experiments or repair your policies.

Write a JSON request under `requests/` and send its absolute path to `/root` using `collaboration.send_message`. Wait for that request's actual receipt, inspect its public evidence, and continue. Never launch the simulator, Runner, providers, other agents, or host CLI yourself. Do not execute shell commands outside your workspace. Ordinary file editing and image viewing within it are allowed. To run arbitrary analysis code, request the sandboxed `analyze` operation.

For a tool return containing image filenames, use the actual image viewer. A filename is not visual evidence. Do not read any old run, reference repository, global skill, session log, hidden evaluator, credential or coordinator file. The host's filesystem access convention is audited; do not mistake a shared user account for an OS security boundary.

Submit a tentative plan with `learn` before the first physical request. Complete concise feedback after each important attempt, then autonomously decide what to try. Do not end after a failure merely because one program failed. Continue until you submit for validation or reach a truthful stopping condition. Do not manufacture a failure or probe to demonstrate a mechanism.

At the end write `findings.md` with the actual outcome, evidence-linked learning (if observed), remaining unknowns, submitted program/dependencies, and actual costs. No independent test is implied by development results. Then report completion to the host.
