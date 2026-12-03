# Consolidated implementation report

Original baseline and verified remote main: `f79e3b64cf8968ec78f1d81575fe38b1431a3fc5`. Branch: `feat/mvp-integration`. Clean on entry. PR #1 and #2 merged. All cached contribution branches are ancestors of main. GitHub CI and Docker success on original baseline; full-stack smoke explicitly uses fixture ONNX/OCR. No public deployment evidence.

## Discovery matrix

|Card|Original acceptance|Dependencies|Status at entry|Implementation evidence, missing checks and next action|
|---|---|---|---|---|
|A00|Product scope, wireframe states; xác nhận flow/FAQ với B/C|-|PARTIAL|Implementation evidence, missing checks and next action|
|B00|Schema/fixture và port được B freeze sau compatibility verification; repo CI skeleton, public account/billing|-|PARTIAL|release-checklist contains planned slides and script. Reconcile with runtime and tested scenarios after A02/C04.|
|C00|3 text + 3 ảnh synthetic; pin model ID, quota/privacy/latency, structured JSON|-|PARTIAL|README/deploy.sh and CI exist. Remove automatic fixture fallback, verify clean real-model build, external release smoke.|
|A01|MV3 action, activeTab, HTTP(S) capture/crop/consent, paste fallback; không gửi ngầm|A00;B00|PARTIAL|PR #2 f0fcde2 prototype HTML + PNG; UX states present. Walk through FAQ, scope and samples with B/C.|
|B01|Docker clean build, GET health public HTTPS, validation/fixture local, CI smoke|B00|PARTIAL|PR #1 25c5499 Python types + schemas; merged. Runtime uses different Go multipart protocol. Verify consumers, obtain hosting evidence and B freeze.|
|C01|Text/image inference; prompt injection isolation, valid assessment and unit mock|B00;C00|PARTIAL|vision-api/inference/export_models.py CLIP prototypes + MiniLM head. No checked-in models or six real calls. Verify pinned export, latency and terms.|
|A02|Same adapter; web upload/paste/fixture, both render all enums/errors, consent|A01;B00|PARTIAL|e5ce858 chrome-ext/background.js analyzeTab captures full viewport automatically; lacks preview, crop, paste, per-request consent. Test activeTab and network boundary.|
|B02|Wire provider, body/image validation, timeout, no-store; deploy real end-to-end|B01;C01|PARTIAL|293304e Dockerfile, compose and three health routes. Baseline Docker CI passed. Resolve secrets, socket, startup and public HTTPS.|
|C02|UNKNOWN fallback, safe actions, 12 dev fixtures + lexical baseline; record real test|C01|PARTIAL|app.py create_app OCR + ONNX, no generative prompt/tools. test_infer.py exercises generated ONNX. Test real text, image and mixed inference + response validation.|
|A03|Fresh Chrome, public web, capture consent network check, states keyboard/mobile web|A02;B02|NOT_STARTED|popup.js renders summary; prototype is static. Implement shared gateway adapter, demo, localized actionable results and retry.|
|B03|Rate/concurrency, no logs, invalid/oversize, 429/timeouts, production rejects mock; all P0 smoke|B02|PARTIAL|vision-api/main.go handleAnalyze calls sidecar WS; validates image, metadata, deadlines. Missing text-only, cache isolation, no-store and real deployment test.|
|C03|30 labeled cases stratified dev/holdout; independent labels, adversarial failures, prompt freeze|C02;B02|NOT_STARTED|Gateway returns errors for sidecar failure. No explicit unknown for insufficient inputs, dev corpus or frozen lexical baseline.|
|A04|Guide URL/steps, 8 slide outline, fixture flows; fix P0 UI only|A03;B03|PARTIAL|CI checks JS syntax/assets only. Run fresh Chrome, keyboard, mobile and public HTTPS acceptance after A02.|
|B04|Clean build/CI, download extension with final API host, actual external smoke and README declarations|B03;A03;C03|PARTIAL|backend/main.go bcrypt/session checks, gateway semaphore. Default admin, shell restart, Docker socket, wildcard origins; run authorization and abuse-control regressions.|
|C04|AI vs baseline same holdout, counts/precision/recall/FP/unknown/latency; limitations evidence|C03|NOT_STARTED|No evaluation directory or independent labels. Prepare dev/holdout split and adversarial checks, obtain two human reviews.|

## Checkpoints

- `767d595` recorded the baseline and consolidated authorization.
- `1236b15` records the integrated candidate, verification and evaluation.

## Consolidated candidate and acceptance

| Task | Status | Local evidence and open acceptance |
|---|---|---|
| A00 | PARTIAL | Original prototype and current shared journey. Official rules PDF rechecked for public accessibility and contest asset declarations. The topic page requires JavaScript. Member B walkthrough and official FAQ confirmation pending. |
| A01 | IMPLEMENTED_UNVERIFIED | MV3 activeTab crop/preview, pasted text and consent. Chromium verified extension-page submit; toolbar capture from an actual HTTP(S) tab still needs manual verification. |
| A02 | VERIFIED | Shared demo and extension adapter submitted real text to the same API and rendered model results. Image and mixed requests confirmed from the API. |
| A03 | PARTIAL | Fresh Playwright Chromium profile, narrow viewport, consent and error recovery. Toolbar capture, keyboard review, visual acceptance and public URL remain. |
| A04 | IMPLEMENTED_UNVERIFIED | Guide, eight slides and 165-second draft. Member B walkthrough remains. |
| B00 | PARTIAL | Active multipart schemas, historical tests and baseline CI. Member B final freeze and hosting/budget verification pending. |
| B01 | PARTIAL | Docker images and real CPU Compose startup verified locally. Public HTTPS health pending. |
| B02 | PARTIAL | Go→WS→ONNX works for text/image/mixed and no-store. Local three-service fixture and real runtime checks passed. Public E2E pending. |
| B03 | PARTIAL | Removed shell/Docker restart and required HMAC secret. Local race, auth, timeout and malformed-image checks. Browser guard wiring and production ingress review remain. |
| B04 | PARTIAL | Build, Compose, isolated service ports, local install and recovery guide. Final origin/HTTPS and external smoke pending. |
| C00 | SUPERSEDED | Local pinned CPU models replace external provider spike. Six-plus synthetic model requests and latency evidence. Model terms and deployment resources need B sign-off. |
| C01 | VERIFIED | Real text, image and mixed ONNX inference. No generative agent or URL fetching. Fixture sidecar tests and gateway race tests passed. |
| C02 | VERIFIED | Unavailable inference surfaces an error with unknown UI state. Insufficient evidence returns unknown. Twelve dev cases and lexical baseline executed. |
| C03 | PARTIAL | Thirty split cases and artifact hashes. No independent labeling. Dev checks include benign OTP warning and image-only blank returns UNKNOWN in holdout. |
| C04 | VERIFIED | Revised preliminary protocol, two frozen fresh evaluations. The older preliminary run missed its recall target. The integrated model meets the targets on the reused synthetic comparison, with limits below. Independent human labeling remains pending. |

These statuses record local evidence and outstanding criteria. Member B controls acceptance and post-merge validation.

## Verification record

- PASS `go test -race ./...`, `go vet ./...` and `go build` in both Go modules. Go 1.26.0, Linux x86-64.
- PASS root contract validator, 11 pytest tests, docs validation, JS syntax, Bash syntax, Compose syntax and diff whitespace.
- PASS inference Ruff and 2 Python tests, including actual fixture WebSocket and ONNX. CI shell smoke extracted from the workflow ran all three services, registered a synthetic account, acquired signed discovery, rejected unauthenticated analysis and classified fixture benign/risky inputs. Ports changed to isolate the local run.
- PASS pinned CPU exports, Docker backend/gateway/inference builds and Compose readiness, and real text/image/mixed requests using local Compose. Remote GitHub CI/Docker success is verified at the original SHA. Candidate GitHub CI is NOT RUN.
- PASS Chromium test in a temporary profile for web and unpacked extension-page consent, real model rendering and reset. The web error test used a simulated 503. Guard test used a synthetic form and simulated extension messaging to verify cancellation and one explicit subsequent submit.
- PASS 10 real-mode multipart requests validated against both active schemas and checked for no-store.
- FAIL quality targets on the frozen candidate. Holdout model TP/FP/FN/TN 3/3/6/3, precision 50%, recall 33.33%, F1 40%, FPR 50%, unknown 5.56%, p95 598.63 ms. Baseline TP/FP/FN/TN 9/0/0/6 using original synthetic transcripts. See [evaluation](../../evaluation/README.md) for protocol and caveats.

## Security and handoff

The extension asks before uploading a locally reviewed capture or pasted text. It has no broad page permissions, and only injects the guard into an opted-in active tab. It never automatically replays a held operation. Control-plane credentials remain in the backend, and legacy default admin credentials are rejected. Gateway and inference are private in Compose; the HMAC secret is required. Raw images are held in memory, and gateway stream state can retain scrubbed evidence excerpts briefly. The proxy and gateway bound request size and concurrency. Production ingress, HTTPS, rate policy and a fresh browser profile still need an external run.

Dev investigation found both weak classification on a clean risky transcript and elevated risk on a benign OCR transcript. See the evaluation report. The next candidate needs targeted text-head and OCR validation on dev before freezing a fresh independently labeled holdout. Member B should review the abstention policy, public ingress, Chrome toolbar capture and guard behavior, anonymous demo load, deployment resources and the model-quality gate. The original candidate was submitted in PR #3. See the upstream merge section for current evidence.

A05/A06 cover final guide/slides and independent walkthrough. B05/B06 cover release freeze, source package, submission and operations. C05/C06 cover final video and independent release AI/video verification.

## Preliminary C04 checkpoint

- `cdbb575` recorded the original release blockers. `16ab65d` added Tesseract Vietnamese/English, updated the MiniLM head using dev diagnosis, and committed frozen sources, labels, images, thresholds, model hashes and protocol before inference.
- Member B authorized synthetic AI labels for a fresh preliminary benchmark. Independent human annotation remains a manual follow-up. Exact and near-exact checks covered 354 known training and evaluation strings.
- PASS Compose rebuild, sidecar readiness, CPU OCR language hashes, three inference tests, full schemas on all 18 requests and Chromium consent/guard regressions. A standalone probe reached the control plane before its sidecar was ready and returned 503, prompting the direct startup script to wait for the gateway health endpoint.
- Preliminary holdout TP/FP/FN/TN 7/1/2/5. Precision 87.50%, recall 77.78%, F1 82.35%, FPR 16.67%, abstention 0%, median 264.34 ms, p95 495.31 ms. Baseline TP/FP/FN/TN 6/0/3/6. The C04 evaluation deliverables exist. Recall remains below 80% and the three ambiguous cases returned LOW.
- A fresh dataset is required to measure further changes as a holdout. Public HTTPS, exact-head remote CI, capture from toolbar and Member B release acceptance remain open.

## Second preliminary benchmark and release packaging

- `baae284` preserves the first preliminary results. `435be02` records the dev-only credential/status correction and frozen second case set before inference. The second preliminary set passed 18/18 response schemas. TP/FP/FN/TN 7/0/2/6, precision 100%, recall 77.78%, F1 87.50%, FPR 0%, abstention 5.56% and p95 438.92 ms. The lexical baseline achieved TP/FP/FN/TN 7/1/2/5. The original 80% recall target remains unmet. Evidence and limits are in [evaluation](../../evaluation/README.md).
- The C04 preliminary evaluation protocol and reports are verified under Member B's revised authorization. Independent annotation and review of the remaining missed warnings are manual acceptance items. Review must preserve the distinction between synthetic evidence and field performance.
- The demo can serve a reproducible extension archive at `/downloads/extension.zip`. It contains only six allowlisted extension assets. The configured `EXTENSION_ORIGIN` determines the analyzer URL and manifest host pattern. External HTTPS and final host acceptance require deployment resources from Member B.

Packaging verification passed Go race and vet in both modules, Compose build and startup, public-route equivalent local ZIP download and loading the downloaded extension in Chromium. The browser test checked keyboard cropping from a 780 × 300 synthetic source, reset consent on crop edit, and verified the actual multipart image was 772 × 300 on the network. Web and extension rendered real inference. The final human toolbar and deployment checks remain open.

## Upstream model merge

The pre-integration feature and remote feature were at `d2f63b17ce578e81c681df9d179467c5e476a2f7`. Main was `03c50710d6c40ae58b93e1dbff7010c663298068` with upstream `d1d53b1` (`switch models`). The common ancestor was `f79e3b64cf8968ec78f1d81575fe38b1431a3fc5`. Local safety ref `backup/mvp-before-model-merge-d2f63b1` protects the pre-merge branch, and worktree was clean before the merge.

| Surface | Difference from merge base | Classification and resolution |
|---|---|---|
| README / deploy | Upstream introduces SigLIP 2 and GLiClass, optional GPU-weight conversion, implicit legacy directory. Feature uses explicit CPU and startup checks. | Requires adaptation. Pinned revisions and packages, FP32 default, distinct bundle directory and verified startup. |
| Extension worker | Upstream adds hostname to existing automatic snapshots. Feature only processes captures, input or guard labels after consent. | Conflicting behavior. Optional visible hostname consent on a captured tab; retained shared adapter and existing permissions. |
| Extension content | Upstream narrows risk triggers and manages dismissals for automatic overlays. Feature intercepts a user-opted-in action without auto-replay. | Superseded automatic flow. Retain relevant Vietnamese/OTP cues and check same action and destination for one-time retry. |
| Inference | Upstream uses natural text for GLiClass, contextual block promotion, SigLIP 2 crop scoring and QR corroboration. Feature includes text-only WS, Tesseract, fixture opt-in and grounded credential signals. | Requires adaptation. Preserve both transports and cues. Use pinned SigLIP image normalization, observed OCR evidence and separate page/crop scoring. |
| Gateway | Upstream adds host prior, scoped region flags and fresh thresholds 0.64/0.78. Feature adds exact-input dedup, UNKNOWN and authenticated isolation. | Regression risk. Limit trusted context to below the warning threshold, require grounding, separate displayed result from EMA, and isolate cache by live sidecar connection and hostname. |
| Tests | Upstream gateway tests auto-merge. Earlier region fixture expected that an ad crop would elevate whole-page scores. | Requires adaptation. Retain scoped directive checks and verify page scores remain separate. Added cache and model integrity regressions. |

### Integration review findings and verification

This is an implementation-assisted self-review of the consolidated diff against `03c5071`.

| Priority | Location | Root cause and impact | Resolution |
|---|---|---|---|
| P0 | `vision-api/inference/model_bundle.py:40` and `app.py` session initialization | Shared filenames and a generic marker could load old ONNX models with a new tokenizer policy. Incorrect scoring was possible even with a healthy sidecar. | New pinned and hashed bundle; FP32 checks; strict ONNX signatures. Missing, legacy and mutated bundles fail to load. |
| P1 | `vision-api/main.go:1273` and `:1315` | Reconnected inference and scoped ad warnings could mix cached decisions with page state. A client region hint could be mistaken for observed text. | Cache binds the live inference connection and context, stores final display data separately from EMA and uses observed evidence. Reconnect, hostname and scoped dedup paths tested. |
| P1 | `vision-api/main.go:471` and `chrome-ext/scan.js:77` | Host context is self-reported. Restoring automatic collection or allowing trusted domains to suppress actionable scores would weaken privacy or warning behavior. | Captured host requires separate opt-in. Host data is not fetched. Trusted domains affect only below-warning scores. |
| P1 | `vision-api/inference/app.py:526` | A high model score could cause a warning on a generic notice or a standalone OTP safety reminder. | Add narrow abstention independent of the model score. Tests cover short notices, protective language, and a separate affirmative request. A longer benign caution still false-flags in the matched set. |
| P1 | `chrome-ext/content.js:30` | A permit could be reused for a changed submitter or form action. | Match the same submitter and exact local destination. Browser test changes destination and verifies a new confirmation, no replay, and no form value in the outbound message. |
| P1 | `backend/main.go:627` | Oversized requests on the demo proxy could become generic 503 failures. | Return 413 for known length and streaming size errors. Verified with a regression test. |

- PASS Go race and vet in both modules, 11 root tests, six contract schemas, documentation, JS and Bash syntax, Compose config and whitespace. PASS Ruff and 13 Python sidecar tests.
- PASS Docker build for all three services, CPU Compose warmup and conditional fixture smoke with auth, token verification and test-only ONNX. The actual bundle is about 1.51 GB on disk. The sidecar used 1.943 GiB after warmup at one local observation. The configured container limit is 5 GiB. GPU and production hosting are unverified.
- PASS ZIP download/load, consent, crop-only upload, no default hostname, and actual ONNX text/image rendering in Chromium. Synthetic guard messaging covers same-page destination changes and one explicit submit. Toolbar screenshot and hostname toggle on real Chrome remain manual.
- The [matched C04 comparison](../../evaluation/README.md) retained the old results. Final recall 100% on 9 risky cases, FPR 16.67% on 6 benign cases, one UNKNOWN among 18, p95 777.03 ms, and 18/18 schema-valid. This is a regression on previously exposed synthetic cases. Independent data remains pending.

No known locally actionable P0 or P1 implementation finding remains. Member B should review broader model false positives and abstention, real Chrome active-tab capture and host consent, public HTTPS/package configuration, and CPU capacity under representative traffic.

The two-parent merge is `eecca492398971c48634819be6d7565e812bfe4a`. The subsequent evidence and guard regression fix is `3019d8167167d9c6762af59be75afd718f7161ca`. The consolidated destination remains [PR #3](https://github.com/beaver-felix/ACL-Injury/pull/3).

## Final targeted review remediation

Original review ecf045beee9df8b866bdd9f5ac820f6e25226add identified two P1 defects and one P2 missed by the prior self-review. The earlier statement that no P1 remained is superseded by this review.

| Finding | Fix | Verification |
|---|---|---|
| P1-01 | Restore ImageNet ONNX input, keep the wrapper conversion exactly once. Update export sanity inputs. No model re-export. | Pinned processor parity across nine full/crop tensors, max error 5.96e-8 within 5e-7. CPU inference and unchanged model hashes. |
| P1-02 | Explicit surface independent of hostname consent. Evaluate grounded blocks before suppressing webpage badges. | 24 real endpoint cases spanning chat/webpage, host absent/present and image/mixed. OTP handover flags, benign contexts remain unflagged. |
| P2-01 | Resolve destinations through href/action/formAction and document base semantics, including effective target. | 11 Chromium synthetic scenarios, destination changes require new permission and unchanged retry passes once. |

Full regression covered Go race/vet, root tests, inference tests, fixture three-service smoke, real CPU Compose build/startup, Chromium smoke, JS/Bash, schemas/docs and whitespace. The old fixture graph expected a different normalization boundary, so its graph now converts the production input into its original synthetic pixel space while retaining its assertions. The corrected C04 matched comparison is documented in evaluation/README.md. Remaining human toolbar capture, public HTTPS and independent labels remain manual/external acceptance items.

## Final popup hotfix and authorized merge

Member B authorized merging PR #3 after the popup fix and exact-head CI. Reviewed baseline 68f4058 exposed that the popup omitted the explicit surface argument. A captured tab now uses webpage whether host sharing is enabled or disabled. Pasted text uses chat. Host disclosure remains opt-in, and crop or hostname edits clear consent.

The actual popup-to-adapter Chromium test captures outgoing FormData with synthetic screenshot and response dependencies. It checks webpage without host, webpage with the approved host, host omission after disabling, crop consent reset, and pasted chat. CI now runs all inference pytest modules (including deterministic SigLIP preprocessing tests), the 11-scenario destination suite and the new popup suite using pinned Playwright. The official-processor numerical parity and real CPU model evidence remain separately recorded in evaluation/. C04 model and metric provenance remain unchanged.

Pending after merge are human toolbar/ZIP testing, public HTTPS and external E2E, deployment CPU/RAM validation, independent human C04 labels and submission materials. This authorized merge does not close those acceptance items.

## 03/12 finalization report

Member B, B05, IMPLEMENTATION. Started from remote main `70aff1627395518322e607ca8d745d30a806be86` on `release/final-submission`. PR #3 was already merged at `0808f5836fdd824ca1357a04cd9334edd0ee3459`. The later tune commit contained unresolved source conflicts, and its [CI](https://github.com/beaver-felix/ACL-Injury/actions/runs/46908700316) and [Docker workflow](https://github.com/beaver-felix/ACL-Injury/actions/runs/46908700471) failed. Runtime recovery checkpoint `86a50de` restores the seven changed runtime/test files from the merged PR. The release branch retains the Go multipart contract and the reviewed preprocessing boundary.

| Check | Result | Evidence |
|---|---|---|
| Root contracts, root pytest and docs | PASS | `uv run --locked python -m scripts.check_contracts`, `uv run --locked pytest -q`, `uv run --locked python -m scripts.check_docs`. Six schemas, 14 negative schema/semantic cases, 11 pytest cases and 21 mapped task IDs |
| Go modules | PASS | `go vet ./...` and `go test -race ./...` in backend and gateway using Linux Go 1.26 |
| Inference | PASS | `uv run --project vision-api/inference --locked --group dev pytest vision-api/inference -q` and Ruff. 17 tests including preprocessing |
| Extension and shell | PASS | `node --check`, `bash -n deploy.sh`, `node tests/browser/popup.cjs`, and `node tests/browser/destination.cjs`. Actual popup multipart with fixture response, 11 effective-destination scenarios |
| Docker and fixture integration | PASS | `docker compose config --quiet`, `docker compose -p scamlens-release build`, and three-service synthetic auth/HMAC smoke adapted to Compose's local ports |
| Real CPU model | PASS | FP32 export, three-service Compose warmup, manifest SHA-256 check, local `/healthz`, 18/18 schema-valid model responses. Warm memory sample 2.128 GiB inference, 16.73 MiB gateway, 127.4 MiB backend |
| Vietnamese OTP | PASS | `uv run --project vision-api/inference --locked --group dev python evaluation/otp_regression.py --font C:/Windows/Fonts/arial.ttf --output <local-output>`. 24 real model requests covering risk/benign, chat/webpage, host omitted/present and image/mixed |
| Browser with downloaded extension | PASS | `node tests/browser/smoke.cjs` using the downloaded ZIP. Model text, keyboard crop/image multipart, web/popup shared adapter, simulated 503 recovery and explicit form retry |
| PDFs | PASS | Eight slides and a one-page A4 guide, rendered and inspected. The guide links to the local stack pending the public origin |
| Public hosting, independent Chrome and submission | BLOCKED | Await approved HTTPS origin, external smoke, independent Chrome walkthrough and registered team leader submission |
| CI and Docker on release branch | NOT RUN | Local checkpoints awaiting authorization to publish and a separate read-only review |

All inputs were synthetic. Docker bound the release control plane to loopback. The gateway and inference stayed private. The ZIP host targets the local release. See the [21-card matrix](finalization-matrix.md), the [runbook](../../submission/README.md) and the [matched evaluation](../../evaluation/README.md) for handoff.
