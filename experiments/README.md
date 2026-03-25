# Experiments

Run the controlled resume benchmark:

```bash
python scripts/run_resume_benchmark.py \
  --output experiments/resume_benchmark_summary.json
```

It validates:

- interrupted transfer resume;
- bytes avoided relative to restart-from-zero;
- final whole-file integrity;
- cross-upload chunk deduplication;
- corrupted-chunk rejection.

The committed result is not a network speed benchmark.
