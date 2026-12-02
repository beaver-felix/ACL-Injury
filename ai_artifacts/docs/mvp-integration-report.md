# Consolidated implementation report

Original baseline and verified remote main: `f79e3b64cf8968ec78f1d81575fe38b1431a3fc5`. Branch: `feat/mvp-integration`. Clean on entry. PR #1 and #2 merged. All cached contribution branches are ancestors of main. GitHub CI and Docker success on original baseline; full-stack smoke explicitly uses fixture ONNX/OCR. No public deployment evidence.

## Discovery matrix

|Card|Original acceptance|Dependencies|Status at entry|Implementation evidence, missing checks and next action|
|---|---|---|---|---|
|A00|Product scope, wireframe states; xác nhận flow/FAQ với B/C|-|PARTIAL|PR #2 f0fcde2 prototype HTML + PNG; UX states present. Walk through FAQ, scope and samples with B/C.|
|B00|Schema/fixture và port được B freeze sau compatibility verification; repo CI skeleton, public account/billing|-|PARTIAL|e5ce858 chrome-ext/background.js analyzeTab captures full viewport automatically; lacks preview, crop, paste, per-request consent. Test activeTab and network boundary.|
|C00|3 text + 3 ảnh synthetic; pin model ID, quota/privacy/latency, structured JSON|-|PARTIAL|popup.js renders summary; prototype is static. Implement shared gateway adapter, demo, localized actionable results and retry.|
|A01|MV3 action, activeTab, HTTP(S) capture/crop/consent, paste fallback; không gửi ngầm|A00;B00|NOT_STARTED|CI checks JS syntax/assets only. Run fresh Chrome, keyboard, mobile and public HTTPS acceptance after A02.|
|B01|Docker clean build, GET health public HTTPS, validation/fixture local, CI smoke|B00|PARTIAL|release-checklist contains planned slides and script. Reconcile with runtime and tested scenarios after A02/C04.|
|C01|Text/image inference; prompt injection isolation, valid assessment and unit mock|B00;C00|PARTIAL|PR #1 25c5499 Python types + schemas; merged. Runtime uses different Go multipart protocol. Verify consumers, obtain hosting evidence and B freeze.|
|A02|Same adapter; web upload/paste/fixture, both render all enums/errors, consent|A01;B00|PARTIAL|293304e Dockerfile, compose and three health routes. Baseline Docker CI passed. Resolve secrets, socket, startup and public HTTPS.|
|B02|Wire provider, body/image validation, timeout, no-store; deploy real end-to-end|B01;C01|PARTIAL|vision-api/main.go handleAnalyze calls sidecar WS; validates image, metadata, deadlines. Missing text-only, cache isolation, no-store and real deployment test.|
|C02|UNKNOWN fallback, safe actions, 12 dev fixtures + lexical baseline; record real test|C01|PARTIAL|backend/main.go bcrypt/session checks, gateway semaphore. Default admin, shell restart, Docker socket, wildcard origins; run authorization and abuse-control regressions.|
|A03|Fresh Chrome, public web, capture consent network check, states keyboard/mobile web|A02;B02|PARTIAL|README/deploy.sh and CI exist. Remove automatic fixture fallback, verify clean real-model build, external release smoke.|
|B03|Rate/concurrency, no logs, invalid/oversize, 429/timeouts, production rejects mock; all P0 smoke|B02|PARTIAL|vision-api/inference/export_models.py CLIP prototypes + MiniLM head. No checked-in models or six real calls. Verify pinned export, latency and terms.|
|C03|30 labeled cases stratified dev/holdout; independent labels, adversarial failures, prompt freeze|C02;B02|PARTIAL|app.py create_app OCR + ONNX, no generative prompt/tools. test_infer.py exercises generated ONNX. Test real text, image and mixed inference + response validation.|
|A04|Guide URL/steps, 8 slide outline, fixture flows; fix P0 UI only|A03;B03|PARTIAL|Gateway returns errors for sidecar failure. No explicit unknown for insufficient inputs, dev corpus or frozen lexical baseline.|
|B04|Clean build/CI, download extension with final API host, actual external smoke and README declarations|B03;A03;C03|NOT_STARTED|No evaluation directory or independent labels. Prepare dev/holdout split and adversarial checks, obtain two human reviews.|
|C04|AI vs baseline same holdout, counts/precision/recall/FP/unknown/latency; limitations evidence|C03|NOT_STARTED|No holdout results or metrics. Freeze before running, compare baseline and real model separately.|
