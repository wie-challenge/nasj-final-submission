# Model choice

No model is connected yet. Nasouj will use hosted models from NVIDIA Build through its OpenAI-compatible API. Model names will be settings, not code, so models can change without code changes.

The Kumo-Anomaly checkpoint is a separate research asset. The pinned Apache-2.0 checkpoint, curriculum config, license, and source manifest are checked into `models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459/`. The release job verifies the pinned checkpoint and config digests and includes them in the versioned backend artifact. The deploy receiver verifies the checkpoint digest before activation. It remains research-only; storing or packaging the asset does not enable inference.

Each model choice is recorded with its name, the date tested, the evaluation results it was chosen on (see `evaluation/`) and its known limits. No model is trained here. `models/artifacts/` stays ignored by default; only this pinned Kumo bundle is tracked. Never load arbitrary user-provided pickle files.
