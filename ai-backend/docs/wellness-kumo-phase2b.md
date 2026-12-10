# Kumo IMU Phase 2B diagnostic

**Outcome:** the bounded synthetic investigation is complete as a negative engineering result. Kumo remains `research_only_unapproved`; no weights, thresholds, or activation state changed. The experiment used a previously consumed seeded synthetic fixture and is not independent qualification.

## Confirmed behavior

- The pinned `kumo-anomaly==1.0.1` checkpoint has 40 target channels, 100-row windows, 10-row steps (90% overlap), 2,439,169 parameters, and no embedded preprocessing. Twelve named IMU feature channels are padded to 40; padded channels are excluded from residual scoring. This verifies tensor dimensions, not semantic compatibility of the pretrained channel representation.
- The SDK's default preprocessing on a retrospective batch is non-causal: changing only rows from 300 onward changed 3,262 values in rows 0–299 (maximum absolute change 0.99994). Do not interpret those batch scores as streaming scores.
- In two actual pinned-SDK calls on the same 100-row causal prefix, changing only excluded later rows left every score identical (maximum delta 0). Fixed-seed inference was reproducible and previously emitted values were unchanged in the wrapper probe. This establishes the prefix wrapper behavior tested here; it does not establish workload suitability.
- With the existing 99th-percentile reference threshold (`0.8814394313`) and the existing 2-second event policy, Kumo reached point precision 0.400, recall 0.025, F1 0.0471, and detected 0/4 injected events. The initial pointwise crossings were isolated single-row flags and were removed by the event policy. Score availability was 100%; false alerts were 13.5 per observation-hour.
- Full 400-row inference used 54.10 CPU seconds, took 53.85 wall seconds, reached 703.2 MiB sampled peak RSS, and processed 7.43 rows/s at one Torch thread. This exceeds the frozen 512 MiB limit. The 100-row prefix probes took 11.51 and 11.65 seconds, with 507 and 503 MiB peak RSS. The imported runtime alone used about 398 MB; model parameters account for 9.76 MB and float32 input tensor for 64 KB. Most measured memory is therefore runtime/framework and intermediate/process overhead rather than weights or input storage. No unsupported optimization or threshold change was used.

## Same-fixture baseline context

The retained `synthetic_comparison.json` uses the same 400-row synthetic evaluation fixture, 100-row reference segment, injection labels, and per-detector 99th-percentile reference threshold policy. The baselines are causal while the pinned Kumo batch path is retrospective, so this is useful engineering context, not an equal operational comparison.

| Detector | Precision | Recall | Point F1 | Event recall | False alerts/hour | Median delay | Score availability | CPU s (ref + eval) | Eval rows/s | Peak RSS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rolling Z-score | 0.9167 | 0.4125 | 0.5690 | 4/4 | 13.5 | 1 s | 95.0% | 0.019 | 20,802 | 86.4 MiB |
| Rolling MAD | 0.8214 | 0.8625 | 0.8415 | 4/4 | 67.5 | 1 s | 95.0% | 0.028 | 14,109 | 86.4 MiB |
| EWMA | 0.5000 | 0.0625 | 0.1111 | 1/4 | 22.5 | 2 s | 95.0% | 0.008 | 49,521 | 86.4 MiB |
| Robust multivariate distance | 0.7660 | 0.4500 | 0.5669 | 4/4 | 49.5 | 1 s | 92.5% | 0.048 | 8,248 | 89.3 MiB |
| Kumo retrospective batch | 0.4000 | 0.0250 | 0.0471 | 0/4 | 13.5 | unavailable | 100.0% | 54.10 | 7.43 | 703.2 MiB |

The lightweight detectors' CPU, throughput and process peak RSS were measured in isolated child processes; each scores the same 100-row reference and 400-row evaluation fixture. Kumo timing and peak RSS come from the separate isolated pinned-SDK diagnostic. The fixture injects behavioral changes into derived feature rows; sensor faults are separately rejected and never counted as behavioral anomalies. These synthetic results do not establish real-world performance. Kumo uses retrospective batch normalization while the baselines are causal online, so latency and causal semantics are not context-matched. The 20-participant/100-event independent evaluation has not been collected and must not use the already-consumed fixture.

## Qualification status

| Gate | Result | Reason |
|---|---|---|
| Input dimensions and score aggregation | PASS (engineering inspection) | Verified against pinned SDK/checkpoint; semantic channel fit remains unproven. |
| Causal prefix property | PASS (bounded wrapper probe) | Exact prefix excluded future rows; SDK default batch preprocessing itself is retrospective. |
| Synthetic diagnostic | COMPLETE, negative | Zero qualifying events under the frozen event policy. |
| Resource acceptance | FAIL | 703.2 MiB exceeds the 512 MiB ceiling; measured throughput is 7.43 rows/s. |
| Independent qualification | NOT RUN | No independent artisan dataset or results. |
| Operational approval | NOT APPROVED | Candidate remains research-only; no release or activation. |

The defensible conclusion is that the poor result has a confirmed preprocessing causality defect in retrospective SDK use and a confirmed mismatch against the frozen synthetic event criteria. Semantic incompatibility of the pretrained channels is still a hypothesis, and independent evidence is insufficient to assess generalization. No fine-tuning, retraining, data collection, threshold tuning, or activation occurred.

Reproduce in the isolated `research/kumo` Python 3.12 environment with `python scripts/diagnose_kumo_imu_phase2b.py --output-dir ...`; the script has a predeclared 480-second runtime cap, three-inference-call cap, and one Torch thread. The JSON and plots in `docs/evidence/kumo-phase2b/` are the tracked evidence. The NPZ arrays remain local because the JSON and plots suffice for review.
