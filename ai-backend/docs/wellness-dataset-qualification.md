# Wellness dataset integrity qualification

The retained WISDM and PPG-DaLiA releases now pass a repeatable local integrity and partition check. Run it with:

```bash
uv run --frozen python scripts/qualify_wellness_datasets.py \
  --root . --artifact-root /path/to/authorized/artifact-checkout \
  --output docs/evidence/wellness-dataset-qualification-2026-12-07.json
```

The artifact checkout contains ignored raw archives and processed Parquet releases; the candidate repository provides the versioned source declarations and validator. The report records all five manifests, file digests, record counts, source archive checksums, license/attribution declarations, split participant counts, and participant/time overlap checks. WISDM's source archive digest is `6e0147f181d8f5275918db65eeb9dc842a0185d37cb6b2f30cbf74ee6e205469`; PPG-DaLiA's is `5772387956e34e2e2dc4c2ddbeb98cb70569d5112fa4c13ee98a17680b84a1f3`. Both source declarations identify CC BY 4.0 and include the original attribution.

`M01` passes artifact integrity, schema/release checks, and participant/time partition isolation. It remains partial on reproducibility: all manifests declare `content_reproducible: true` and `byte_reproducible: false`; this qualification did not regenerate preprocessing outputs and compare bytes. Existing versioned releases were preserved unchanged.
