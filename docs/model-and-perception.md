# Model and perception setup

Studio uses a coding agent to generate a complete program for the current task. The Runtime executes that program through its tools and stores the resulting feedback for review. For each experiment, record the provider, model ID, access mode and Meta condition.

## Coding agent

Install Node 22 or later, then run `bash scripts/install-official-coding-agents.sh` from the checkout to install the pinned Codex and Claude Code clients locally. Existing official CLI installations can be selected with `ROBOL2L_CODEX_BIN` and `ROBOL2L_CLAUDE_BIN`.

In **Tasks & models → Model profiles**, choose the access mode and enter the model. Codex plan mode uses the service account’s existing ChatGPT login. Codex API mode needs the Responses API, and Claude Code API mode needs the Anthropic Messages API. In API mode, enter the endpoint and the name of the environment variable that holds the key. Supply the key to the server environment using the service account, then save the profile and use **Test active API** to check the route. The test sends a real request and may incur a small API charge.

## Perception

The reference deployment supplies text segmentation through SAM3 and grasp proposals through Contact-GraspNet. The [dependency manifest](../config/dependencies/perception-lock.json) records source revisions and weight digests. Keep the perception packages separate from the control environment. The reference perception environment uses Python 3.12, PyTorch 2.9.1 with CUDA 12.8 and torchvision 0.24.1.

Use [`config/perception.json`](../config/perception.json) for provider settings. The launcher reads the selected weights from `.robol2l/perception/weights.json`. Use provider-supported weights, verify the digests, and confirm perception readiness from a known RGB-D observation before a physical run. The [operator tutorial](operator-reference.md) describes how to preserve the model inputs, revisions and feedback when exporting a run.

## Install the reference providers

Run from the checkout on the target Ubuntu host after installing the control environment. Obtain authorized checkpoints from the [SAM3 source](https://github.com/Max-Fu/sam3) and [Contact-GraspNet port](https://github.com/uynitsuj/contact_graspnet_pytorch) specified by the lock. Use the trained model.pt and matching config.yaml from the same Contact-GraspNet checkpoint directory. The project pins both weights, but the matching YAML must be verified by the operator against its upstream source. Set SAM3_PT, GRASP_PT and GRASP_YAML to absolute paths. The installer does not fetch private weights.

```bash
.venv/bin/python scripts/setup-franka-perception.py --verify-only --sam3 "$SAM3_PT" --grasp "$GRASP_PT"
.venv/bin/python scripts/setup-franka-perception.py --sam3 "$SAM3_PT" --grasp "$GRASP_PT" --grasp-config "$GRASP_YAML"
```

The second command installs the two pinned sources and submodules, stages local weights and their manifest, checks CUDA, installs the inference environment and records pip freeze in .robol2l/perception/environment.txt. Changed vendor sources or conflicting staged checkpoints cause a refusal. Inspect the named files and use a fresh checkout to switch versions. If Decord metadata is rejected on CPython 3.12, pass --decord-wheel with the original decord-0.6.0-py3-none-manylinux2010_x86_64.whl from [PyPI](https://pypi.org/project/decord/0.6.0/#files). The helper verifies the original digest before correcting its wheel tag.

### Check inference without a robot

Use a previously recorded aligned RGB-D file from a Runtime observation directory, with arrays rgb, depth_m (metres) and intrinsics (3 by 3). Select a frame and a visible, graspable object known to produce candidates. This check requires trained weights and a GPU. It does not open a camera or robot and it does not download example data.

```bash
.venv/bin/python -m robol2l_deploy.platforms.franka.perception_check "$ARCHIVED_NPZ" --query "$OBJECT_DESCRIPTION"
```

This starts missing local providers and leaves them running for Studio. Check the service identities on 8114 and 8115, loaded weights, positive mask_pixels and candidates, frame digest and motion_sent=false. Inspect .robol2l/perception/sam3.log and contact_graspnet.log on failure. Stop any stale providers using the local maintenance procedure before changing versions. A correct API title alone cannot establish the running checkpoint digest. A frame with no candidates fails this particular positive check and may simply be a poor choice of scene. No real-world grasp or collision clearance is established.
