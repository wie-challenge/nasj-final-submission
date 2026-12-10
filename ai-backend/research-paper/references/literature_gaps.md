# Literature gaps for a submission-ready review

The current bibliography is intentionally provisional. Before submission:

1. Verify the original EmpaticaE4Stress dataset paper and dataset version
   against the actual training export and manifest; confirm licensing and
   permissions independently.
2. Retrieve and cite the exact NVIDIA Kumo/NV-Tesseract research paper,
   upstream model card, and versioned source revision. The integration package
   pins Kumo-TS but the full checkout is not bundled.
3. Add primary literature on wearable HR/EDA signal quality, EDA preprocessing
   and motion artifacts, and stress/exercise physiological confounding.
4. Review time-series anomaly detection surveys plus representative
   forecasting, reconstruction, imputation and diffusion methods. Explain
   why these baselines are relevant and avoid unsupported state-of-the-art
   claims.
5. Add studies on participant leakage, subject-independent evaluation and
   external validity for wearable physiology.
6. Add principled references for cluster bootstrap and paired comparisons;
   state all resampling assumptions and multiplicity decisions.
7. Add reporting guidance for diagnostic/clinical prediction only if the
   eventual claim enters that scope; the present study is not a diagnostic
   accuracy study.

Do not cite internal NASJ phase reports as peer-reviewed science. They are
implementation and evidence records only.
