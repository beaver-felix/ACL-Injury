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

## Preliminary benchmark authorized by Member B

The development-only OCR and MiniLM changes were frozen at `16ab65df8175f76cf15bc43561ef70d32029c95f`. On 12 dev cases, TP/FP/FN/TN changed from 5/1/1/3 to 5/0/1/4. The missed risky case changed from d06 to d04. The second candidate's dev recall was 83.33%, FPR 0%, p95 415.26 ms and schema-valid rate 100%.

The preliminary holdout was run once on that checkpoint. The 18 labels are AI-generated synthetic ground truth and have no independent human annotation. The results cover these examples only.

| Method | TP / FP / FN / TN | Precision | Recall | F1 | FPR | Abstention | Median / p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| ONNX + Tesseract + gateway | 7 / 1 / 2 / 5 | 87.50% | 77.78% | 82.35% | 16.67% | 0% | 264.34 / 495.31 ms |
| Lexical baseline with transcript | 6 / 0 / 3 / 6 | 100% | 66.67% | 80.00% | 0% | 0% | — |

All 18 requests passed the full response schema. FPR, schema validity and p95 met the targets. Recall missed 80% by one flagged case. All three ambiguous cases returned LOW. The two datasets differ, so changes from the original holdout are descriptive only. See the [frozen protocol](preliminary-protocol.md), [CSV](preliminary-holdout.csv), and [case results](preliminary-results.json).

## Second fresh preliminary benchmark

The follow-up changed the credential-handover cue and short generic-status handling based on the dev split. The same exported model bundle and gateway thresholds were used. The second 18-case dataset and images were committed at `435be0221c33a299b8409d5022ff081ae7538356` before its first run. The old preliminary dataset was excluded. The [protocol](final-preliminary-protocol.md) defines the data checks and scope.

| Method | TP / FP / FN / TN | Precision | Recall | F1 | FPR | Abstention | Median / p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| ONNX + Tesseract + credential cue + gateway | 7 / 0 / 2 / 6 | 100% | 77.78% | 87.50% | 0% | 5.56% | 266.81 / 438.92 ms |
| Lexical baseline with transcript | 7 / 1 / 2 / 5 | 87.50% | 77.78% | 82.35% | 16.67% | 0% | — |

All 18 responses passed the full response schema. Recall remained one flagged case short of the 80% target. Two ambiguous cases returned LOW and one returned UNKNOWN. This benchmark uses AI-generated labels without independent human review. Differences between the two preliminary runs are descriptive because the datasets differ. The raw sanitized [results](final-preliminary-results.json) retain the IDs, labels, predictions, HTTP status, timing and validity. Inference mode was model for all 18 valid responses.

## Upstream model switch comparison

The merge at `eecca492398971c48634819be6d7565e812bfe4a` integrated upstream GLiClass multilingual and SigLIP 2. The pinned FP32 [bundle manifest](upstream-model-bundle.json) records the model revisions, preprocessing identity and hashes. Tesseract and the original lexical baseline stayed in place. The gateway uses fresh-session thresholds of 0.64 for MEDIUM and 0.78 for HIGH. The actual browser flow and comparison both used real ONNX inference. The benchmark uses the same 18 previously exposed cases and frozen PNGs as the second preliminary run, with the same CPU host and metric definitions. The labels were AI-generated and have no independent human annotation.

| Pipeline on the same 18 cases | TP / FP / FN / TN | Precision | Recall | F1 | FPR | Abstention | Median / p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Historical MiniLM / CLIP | 7 / 0 / 2 / 6 | 100% | 77.78% | 87.50% | 0% | 5.56% | 266.81 / 438.92 ms |
| Integrated GLiClass / SigLIP 2 before follow-up | 9 / 1 / 0 / 5 | 90% | 100% | 94.74% | 16.67% | 0% | 505.46 / 638.38 ms |
| Integrated GLiClass / SigLIP 2 with evidence fixes | 9 / 1 / 0 / 5 | 90% | 100% | 94.74% | 16.67% | 5.56% | 480.65 / 777.03 ms |
| Lexical baseline with transcript | 7 / 1 / 2 / 5 | 87.50% | 77.78% | 82.35% | 16.67% | 0% | — |

All 18 final responses passed the full schema. The remaining benign false positive was a longer protective warning. Of the three ambiguous cases, one returned UNKNOWN and two returned LOW. The follow-up rejected a generic notice as insufficient evidence and fixed a short OTP safety reminder on dev. Final dev TP/FP/FN/TN was 6/0/0/4 and both ambiguous dev cases returned UNKNOWN. A model-quality claim outside this reused synthetic set still requires an independently reviewed fresh dataset.

[Initial matched results](upstream-comparison-results.json) · [Final matched results](upstream-regression-results.json) · [Initial code and case checksums](upstream-comparison.sha256) · [Final checksums](upstream-regression.sha256)

Reproduce the final controlled comparison after exporting the pinned bundle, starting Compose, and checking the frozen source and fixture hashes.

```bash
sha256sum -c evaluation/upstream-regression.sha256
vision-api/inference/.venv/bin/python evaluation/run.py \
  --split holdout --cases evaluation/final-preliminary-holdout.csv \
  --images-dir evaluation/fixtures/final-preliminary \
  --output /tmp/scamlens-upstream-regression.json
```

## Targeted review correction

The reviewed ecf045b pipeline applied SigLIP normalization before an ONNX wrapper that expected ImageNet-normalized input. The correction restores that graph input contract. The graph, model revisions and SHA-256 hashes remain unchanged. Nine full-image/crop tensors matched the pinned official processor at the equivalent backbone boundary with max absolute error 5.96e-8 (tolerance 5e-7). Letterbox geometry remains an application choice. See preprocessing-parity.json.

Twenty-four real CPU HTTP combinations covered the identical OTP request image, protective advice and legitimate login notice, chat/webpage, omitted/neutral host, and image/mixed inputs. All passed. Eleven Chromium destination scenarios covered base URI, anchor, form action, submitter formaction, frame target, default actions and single-use retries.

The corrected matched C04 run retains TP/FP/FN/TN 9/1/0/5, precision 90%, recall 100%, F1 94.74%, FPR 16.67%, abstention 5.56% and 18/18 valid responses. Median/p95 were 489.83/637.49 ms versus historical 480.65/777.03 ms. Ambiguous outcomes remain two LOW and one UNKNOWN. final-13 remains the benign false positive. No thresholds were tuned against this reused set. AI-generated labels and prior exposure limit the evidence. See targeted-results.json, targeted-freeze.sha256 and otp-regression-results.json.

## 03/12 release candidate reproduction

Runtime checkpoint `86a50de` restores the inference, gateway, model export code and browser workflow of PR #3 (`0808f58`). Re-exported the same pinned GLiClass and SigLIP 2 revisions in FP32 on Linux x86-64 with the README command dependencies. The two generated ONNX checksums differ from the previous export. The tokenizer checksum matches. Compose verified the new manifest and started inference with Tesseract Vietnamese/English on CPU. [Exact manifest](release-model-bundle.json).

Re-ran the same 18 exposed synthetic cases and frozen images with `evaluation/run.py --split holdout --cases evaluation/final-preliminary-holdout.csv --images-dir evaluation/fixtures/final-preliminary --output <new-report.json>`. The pipeline and thresholds match the reviewed release runtime. New TP/FP/FN/TN is **9/1/0/5**, precision **90%**, recall **100%**, F1 **94.74%** and FPR **16.67%**. The lexical baseline scores 7/1/2/5 on the same cases given the clean transcripts. The one false positive is `final-13`. One of three ambiguous cases was UNKNOWN. All 18 responses were from the real model and passed schema. Observed HTTP p50/p95 from the local machine were **608.09/798.14 ms**. [Per-case results](release-regression-results.json).

The measured latency reflects a warm local CPU stack and the AI-generated dataset has already been exposed. Independent human labels and a fresh generalization dataset remain pending.

The endpoint OTP suite passed its 24 real requests using Arial for the synthetic Vietnamese screenshots on Windows. It exercised the risky handover and two benign messages with both image input modes, both surfaces and optional hostname. [Per-case OTP results](release-otp-results.json).
