# Synthetic evaluation

## First frozen candidate (1236b15)

The pinned CPU stack was evaluated on 30 author-labeled cases, with 12 dev and 18 holdout. Labels are synthetic and require two independent human reviews. The holdout has 9 risky, 6 benign and 3 ambiguous cases. Across both splits there are 13 image-only, 11 text-only and 6 mixed cases. Images were generated in memory from the supplied messages using Pillow and Noto Sans. No real messages or scan images were retained. The exporter checks a separate set of text examples and those scores are excluded from this report.

`freeze.sha256` locks the fixture data, runner, exported models and risk policy. An initial run used an older local process after a port collision. The JSON files report the rerun against the Docker build with the frozen code. Both runs exposed the same holdout labels. No retuning occurred between those runs. Later development results are recorded separately below. Treat the original holdout as exploratory evidence.

Run on Linux x86-64, Intel Core i5-12500H, local Docker with the CPU provider and one request at a time. To reproduce the original measurement, use commit `1236b15` and the original model hashes.

```bash
sha256sum -c evaluation/freeze.sha256
vision-api/inference/.venv/bin/python evaluation/run.py \
  --split holdout --font /usr/share/fonts/noto/NotoSans-Regular.ttf \
  --output /tmp/scamlens-holdout.json
```

HIGH and MEDIUM count as flagged. Risky UNKNOWN counts as a missed flag. Benign UNKNOWN counts as unflagged under this binary protocol. Ambiguous cases are reported separately. Latency is client round-trip in warm local conditions, with nearest-rank p95. The lexical baseline saw the original synthetic transcript even on image-only cases. That gives the baseline cleaner text than the OCR pipeline sees and makes its perfect score on this small authored set unsuitable as a generalization estimate.

| Holdout method | TP / FP / FN / TN | Precision | Recall | F1 | FPR | UNKNOWN | p50 / p95 |
|---|---|---|---|---|---|---|---|
| ONNX + OCR + gateway policy | 3 / 3 / 6 / 3 | 50% | 33.33% | 40% | 50% | 5.56% | 400.95 / 598.63 ms |
| Lexical baseline with transcript | 9 / 0 / 0 / 6 | 100% | 100% | 100% | 0% | 0% | — |

The model missed recall ≥80% and FPR ≤25%. All 18 responses passed the runner's minimal shape and mode check and p95 was within 15 seconds. Full schema checks are recorded in the integration report separately. Per-case outcomes are in [holdout-results.json](holdout-results.json) and [dev-results.json](dev-results.json). Review missed detections and false alerts using dev cases, then obtain an independently labeled fresh holdout before making release claims.

## Dev diagnosis

A CPU comparison of OCR text, the clean synthetic transcript and CLIP yielded different failure modes. For risky d06 the text risk score was 0.436 from OCR and 0.232 with the clean transcript; CLIP was 0.451. Better OCR alone would leave this miss unresolved. For benign d10, OCR text scored 0.869 while the clean transcript scored 0.017, indicating that OCR handling and block selection need targeted testing. These are raw per-stage heuristic scores from dev, before gateway fusion. They were used to identify remediation work. The model and policy hashes stayed fixed.

## Fresh holdout workflow

1. Two humans independently label a fresh synthetic set of 18 cases and agree on labels before the run. Keep the cases hidden from model development until the candidate and review policy are frozen.
2. Use CSV headers `id,split,label,modality,message,companion` with unique IDs, `split=holdout`, and 9 risky, 6 benign, and 3 ambiguous labels. Use text, image and mixed input. For image and mixed cases, the runner renders `message` into a local synthetic image. Mixed cases require complementary pasted text in `companion`. Keep text short enough for the recorded renderer and the product limits.
3. Record checksums for the reviewed CSV and the candidate source, model bundle, OCR language files and font. Start that candidate on a clean local endpoint and execute the command below once.
4. Retain the sanitized report. Compare recall, FPR, schema validity and latency to the original gates. If model development continues after viewing the results, gather a separately labeled set before claiming independent performance.

```bash
vision-api/inference/.venv/bin/python evaluation/run.py \
  --split holdout --cases /path/to/reviewed-holdout.csv \
  --font /usr/share/fonts/noto/NotoSans-Regular.ttf \
  --output /tmp/scamlens-reviewed-holdout.json
```
