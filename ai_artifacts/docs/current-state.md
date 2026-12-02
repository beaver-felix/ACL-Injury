# Current state

Remote `main` verified at `f79e3b64cf8968ec78f1d81575fe38b1431a3fc5`. The consolidated candidate is on `feat/mvp-integration`, pending Member B's review. PR #1 merged the original contract foundation and PR #2 merged the UX prototype. Baseline CI and Docker ran successfully on main.

The runtime uses the Go control plane and Vision Gateway, a Python ONNX sidecar with configurable OCR, DuckDB for accounts and gateway configuration, and one scan interface shared by the MV3 popup and browser demo. The candidate uses the [multipart contract](api-contracts.md). The earlier JSON schemas and fixture tests document the original proposal.

Consult the [integration report](mvp-integration-report.md) for evidence, review criteria, local checkpoints and open acceptance gates. Human browser acceptance, public hosting and publication remain separate from local verification.

Member B authorized an AI-labeled preliminary C04 benchmark. Candidate `16ab65d` uses Tesseract Vietnamese/English in Compose and an updated MiniLM head. The frozen preliminary run returned recall 77.78%, FPR 16.67%, p95 495.31 ms and 18/18 schema-valid responses. At `435be02`, a second fresh 18-case preliminary run produced recall 77.78%, FPR 0%, abstention 5.56%, p95 438.92 ms and 18/18 schema-valid responses. The 80% recall target remains open. Independent human labeling, public hosting and production CI remain pending. See the [preliminary evaluation](../../evaluation/README.md).
