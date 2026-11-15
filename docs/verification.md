# Verification — 2026-11-15

- Python 3.10, standard library. 12 software tests passed.
- Covered: pause during an atomic tool call, switching exclusion, model configuration persistence, hardware-unconfigured refusal, immutable imported guidance, trial history, interruption on process restart, stale observation blocking, tool allowlist, HTTP request restrictions and secret field rejection.
- Browser verified Chinese/English labels, experiment creation, demonstration execution, waiting for operator, recording an operator response, re-observation and completion.
- Inspected the rendered flow, recovery branches, configuration form, evidence and timeline.
- Demo uses deterministic fixtures only; no model inference, simulator or physical robot was run.
- OpenAI-compatible transport is implemented but has not been verified against a real provider. Franka adapter, calibration, planning and ASPIRE MCP bridge remain unimplemented integration boundaries.
- Historical main docs/configs/tools retained as reference only; new packaging and entrypoint do not import the old training modules.
