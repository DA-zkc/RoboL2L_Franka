# FR3 control handover and controller reflex on 8 December 2026

All times are Asia/Shanghai. The physical experiment record is `01ffc3f568714f2ab1ca1b0f60d5f16e`. Its evidence and the Runtime event log remain in the station's local storage. No motion was replayed during the investigation.

| Time | Recorded evidence |
| --- | --- |
| 18:28:53 | During v01/c002 the Runtime recorded a pause, revocation of motion authorization and loss of the last control page. The old log does not say whether the operator refreshed, closed the page or lost the browser connection. |
| 18:29:18 | The previously dispatched trajectory completed. Desk confirmed release of ownership. The experiment paused at the dispatch boundary. |
| 18:29:38 | An explicit request to enable FCI returned Active. |
| 18:34:57 | In v02/c001 the trajectory call at line 52 returned a libfranka reflex with velocity and acceleration discontinuity errors. The final control trace samples reported a command success rate of 0.87. These records cannot isolate host scheduling, network transport or the device as the original cause. |
| 18:34:58 | The old fault handler read the reflex state, requested Programming and recorded Desk confirmation. Studio retained ownership. |

## Behavior after the repair

- A normal reload rotates the old page key. An explicit page close leaves an eight-second window for a reload. An unexpected live-stream disconnect invalidates the old key and permits only its same-tab ticket to reconnect until the last heartbeat expires. Server-sent data alone cannot extend ownership. If no page returns, the Runtime stops further dispatch and verifies release. No movement or Desk command is replayed when a tab returns.
- After a latched execution fault, the physical adapter reads controller state and records its classification. It does not request Programming, enable FCI, recover or reset. This applies to ordinary attempts and independent replays. An operator can still use Manual control and Safety & recovery after inspecting the station.
- Software regressions exercise running experiments, stream teardown, late page-close notifications, lost bootstrap responses, lease rotation, explicit close, silent expiry and reflex classification. They do not establish that a physical link can never fail or that the robot will never enter protective stop. The repair does not change motion limits or the installed trajectory generator.

## Repeated software checks for control ownership and FCI

The tests use a disposable Runtime, synthetic camera data, a simulated Desk and ephemeral loopback ports. A separate source copy and temporary home keep the station's credentials, experiments and live services out of the test. These checks cover the console's behavior when a connection changes. They do not measure the reliability of the physical FCI link.

| Condition introduced in the test | Required observation |
| --- | --- |
| The server registers or reconnects a page, but its reply never reaches Chromium | Retrying that registration returns the same live page and single-use handoff. Reading the reply again does not extend the heartbeat. No Desk command is replayed. |
| Tab close, stream loss and reload notifications arrive in different orders | The old page cannot authorize writes. A valid replacement keeps the experiment and its control. Closing a second tab leaves the first usable. |
| A running experiment receives a request to change mode, activate FCI or release control | The Runtime reports busy. Execution, FCI and ownership remain unchanged. On confirmed loss of the last page the watchdog stops further dispatch and verifies release. |
| The operator closes the requesting tab while waiting for Grant, with another tab still open | The remaining tab stays valid. The closed tab cannot finish the pending Programming or FCI command. |
| FCI is already active, or the mode, brakes or recovery state blocks activation | The FCI action makes no control request and sends no activation. If a grant is needed, state is read again after Grant. |
| Desk changes FCI or mode externally | The open Manual control page updates from fresh readings without sending a corrective command. |
| A controller reflex occurs during execution | The Runtime keeps its fault latch and reads the cause. No automatic Programming, recovery or replay is requested. |

The control continuity unit test uses 100 deterministic seeds with 16 reloads per seed. Each reload varies the ordering and timing of stream termination, page close and replacement. Browser runs separately drop real HTTP responses from the mock Runtime after it has processed the request.

To repeat the focused checks from the repository root, use the software environment described in the README. Each browser invocation starts a new mock station and Chromium process.

```sh
export STUDIO_PYTHON="${STUDIO_PYTHON:-$PWD/.venv/bin/python}"
for round in 1 2 3 4 5; do
  PYTHONPATH=.:tests "$STUDIO_PYTHON" -m unittest test_control_continuity test_panel_presence test_desk_panel test_session_shutdown test_desk_unlock test_franky_adapter test_experiment_reload || exit 1
  node studio_preview/tests/browser.cjs --desk-only || exit 1
done
```

### Results on 8 December

All 74 targeted backend tests passed in five consecutive runs. The Chromium test passed five runs with lost registration responses and another five with external mode and FCI changes added. The full Studio browser regression, seven experiment fault and replay checks, and 39 recovery-button scenarios also passed. A second local source snapshot including the concurrent review-workflow changes passed the same five backend runs and one focused browser run. No production service was restarted and no physical command was sent.
