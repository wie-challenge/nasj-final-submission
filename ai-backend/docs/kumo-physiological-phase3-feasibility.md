# Kumo physiological Phase 3 feasibility

## Baseline

The isolated research branch starts from `3f78a0f9259c6df92ccec0f8bde668edd9f88e62` in the `ai-backend` repository. The pre-existing checkout on `feat/wellness-dataset-engineering` remains untouched.

The pinned NVIDIA source at `ad459475d1302fc8365e7117e39837a8ecb6a7e3` provides `Kumo-Anomaly/examples/finetune_example.py`. It reads numeric CSV columns, removes configured metadata columns, replaces non-finite values, then forward-fills, backward-fills, and zero-fills remaining gaps. It temporally splits one CSV unless an independent validation CSV is provided. `FeatureAdapter.fit` is applied to training rows and reused for validation. It creates sliding windows of default length 100, uses complementary segment masks, and calls `TSDiffuser_Generic` with its masked diffusion training objective. The training example initializes from the pretrained checkpoint with `strict=False`, then passes all model parameters to AdamW. This is full-model fine-tuning. It does not expose selective freezing or parameter-efficient adaptation. Optimizer defaults are AdamW, learning rate `1e-5`, weight decay `1e-6`, and gradient clipping `1.0`. Best validation loss selects the checkpoint. Outputs include best and final checkpoints, metrics, and a YAML config.

The example does not have a physiologically meaningful channel mapping. A narrow physiology vector would be expanded by `FeatureAdapter` to the checkpoint target dimension of 40. A shape-compatible vector alone does not establish useful channel semantics. The generic CSV fill policy can hide missing or poor-quality sensor periods, so it must not be used for raw physiological inputs without upstream quality filtering and explicit missingness handling.

## Initial smoke result

A one-epoch smoke used the actual upstream fine-tuning script, pretrained checkpoint, batch size 1, 100-row windows, and 400 generated rows with three numeric context channels. Training and validation losses were finite (`0.078861` and `0.054943`). The best checkpoint saved and loaded with `torch.load(..., weights_only=True)`. The model has 2,439,169 floating-point parameter values. A monitored rerun took 8.1 seconds wall time and peaked at 1,741,221,888 bytes RSS on CPU.

The pinned isolated environment has PyTorch `2.7.1+cpu`, `torch.version.cuda=None`, and `torch.cuda.is_available() == False`. Therefore no CUDA allocation, GPU forward/backward pass, or GPU resource measurement has been established. The smoke establishes CPU training-path feasibility only. The synthetic CSV is an engineering fixture, not physiological evidence.

## Feature contract

`configs/wellness/physiological_features_v1.json` defines a proposed 1 Hz trailing 60-second feature contract. It separates quality metadata from model channels, excludes pulse-rate variability until beat-level quality is demonstrated, and specifies training-participant-only normalization. The schema remains a research proposal until validated against source files and signal-processing tests.

## Acquisition status

EmpaticaE4Stress remains unavailable to this environment because its Mendeley endpoint returns an automated HTTP 403 challenge. `data/sources/empatica_e4_stress.yaml` records source metadata while explicitly leaving archive contents and protocol annotation availability unverified.

PhysioNet acquisition completed outside Git under `<data-root>/physionet-wearable-1.0.1`. The public bucket contained 709 objects (708 entries in `SHA256SUMS.txt`, plus the checksum file). `sha256sum -c SHA256SUMS.txt` passed for every listed object. The downloaded tree is 259,499,312 bytes. The checksum manifest SHA-256 is `9f9b292b0d2827592c328706e16c8ec1855482cb23946ca57218453247579d8c`. The supplied license file identifies ODC Attribution License 1.0. The repository contains 36 participants and 100 session directories across STRESS (37), AEROBIC (31), and ANAEROBIC (32), including split recordings as separate directories.

The official `README.txt` confirms participant identifiers with `Sxx` and `fxx` prefixes, first-row UTC start time and second-row sampling frequency in Empatica CSVs, and IBI values in seconds. The data dictionary reports EDA at 4 Hz in microsiemens, skin temperature at 4 Hz in Celsius, BVP at 64 Hz, HR at 1 Hz in BPM, three-axis ACC at 32 Hz in 1/64 g, and event marks in seconds. The dataset also provides self-reported stress levels and `data_constraints.txt`.

The supplied constraints report duplicated STRESS recordings for S02, invalid PPG and temperature for f07 because the protection dock remained on, and split STRESS recordings for f14 after Bluetooth loss. AEROBIC S03 and S07 ended early, S11 is split across files, and S12 has no session. ANAEROBIC S01 has an empty IBI file, S06 ended before its final sprint, and S16 is split across files. These require explicit session curation and quality exclusions before any evaluation. The dataset is reserved for external evaluation. No PhysioNet values were used for feature design, fitting, calibration, or model selection.
