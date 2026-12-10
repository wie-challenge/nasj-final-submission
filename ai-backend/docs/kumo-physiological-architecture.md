# NASJ physiological research architecture

Solid arrows show historical data flow or an implemented interface. Dashed
arrows show lineage references or governance constraints.

```mermaid
flowchart TB
  subgraph ARCHIVE["Archived research · historical execution"]
    DATA["Private physiological datasets<br/>Participant-disjoint train, calibration and evaluation"]
    FE["Archived feature engineering<br/>Aligned HR, calibrated EDA and motion"]
    MODEL["Pretrained Kumo and fine-tuned Kumo<br/>Archived training and evaluation"]
    BASE["Persistence · rolling median<br/>EWMA · linear trend"]
    FREEZE["Frozen preprocessing, scaling and thresholds<br/>Manifests, checkpoint and research evidence"]
    DATA --> FE
    FE --> MODEL --> FREEZE
    FE --> BASE --> FREEZE
    FE --> FREEZE
  end
  subgraph OFFLINE["Research-only offline interface · synthetic qualification"]
    INPUT["Engineered observations at 1 Hz<br/>hr_bpm · eda_us · motion_energy_g · acc_magnitude_g"]
    QUALITY["Historical quality gates<br/>Missing values, cadence, alignment and session boundaries"]
    WINDOW["100 observations<br/>90 history + 10 reconstruction targets"]
    SCALE["Frozen scaling and masks"]
    WIRE["Isolated worker protocol<br/>Synthetic worker in local qualification"]
    SCORE["Method-specific scoring and frozen thresholds<br/>Kumo contract and statistical baselines"]
    HEALTH["M06 · structured offline reporting<br/>Rejected windows and worker failures"]
    INPUT --> QUALITY --> WINDOW --> SCALE --> WIRE --> SCORE --> HEALTH
    SCALE -->|"baseline compatibility"| SCORE
  end
  subgraph MLOPS["Private research MLOps"]
    LINEAGE["M01 · dataset, split and evidence lineage"]
    STORE["M02 · private artifact import and recovery<br/>Receipt, content-addressed storage and local backup"]
    TRACK["M03 · historical MLflow tracking<br/>Aggregate metrics and digest references"]
    CATALOG["Private research catalog<br/>Executable registration deferred"]
    QUAL["M04 · immutable research qualification<br/>Production eligibility denied"]
    LINEAGE --> STORE --> TRACK --> CATALOG --> QUAL
  end
  subgraph PROD["NASJ operational boundary"]
    APP["Production API and worker<br/>Independent of research artifacts and runtime"]
    ACT["Existing activity model infrastructure<br/>Separate Python activity classifier profile"]
    AUTH["M05 · mandatory model authorization<br/>Signature, numeric format, compatibility and bound M04 evidence"]
    FALL["Deterministic fallback"]
    DENY["No active production Kumo loader<br/>No active physiological detector"]
    ACT --> AUTH
    AUTH -->|"denied or unavailable"| FALL
    AUTH -.->|"research ineligible"| DENY
  end
  FREEZE --> LINEAGE
  FREEZE -.->|"frozen contract identities"| SCALE
  STORE -.->|"verified reference"| INPUT
  HEALTH -.->|"offline evidence"| QUAL
  QUAL -.->|"eligibility denied"| DENY
```

The interface accepts already-engineered observations. Physical PPG or EDA
acquisition is outside this implementation. IMU motion channels cannot supply
HR and calibrated EDA. Archived Kumo execution is historical, and local
interface tests used synthetic workers. The deployed application has no
candidate-loading path. M05 gates the existing activity controller.

[Offline input and scoring](kumo-offline-physiology.md) ·
[Statistical baselines](kumo-statistical-baselines.md) ·
[Model lineage](kumo-research-catalog.md) ·
[Authorization call paths](kumo-k09-qualification.md#k09b-model-authorization)
