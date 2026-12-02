# Current state

Remote `main` verified at `f79e3b64cf8968ec78f1d81575fe38b1431a3fc5`. The consolidated candidate is on `feat/mvp-integration`, pending Member B's review. PR #1 merged the original contract foundation and PR #2 merged the UX prototype. Baseline CI and Docker ran successfully on main.

The runtime uses the Go control plane and Vision Gateway, a Python ONNX sidecar with configurable OCR, DuckDB for accounts and gateway configuration, and one scan interface shared by the MV3 popup and browser demo. The candidate uses the [multipart contract](api-contracts.md). The earlier JSON schemas and fixture tests document the original proposal.

Consult the [integration report](mvp-integration-report.md) for evidence, review criteria, local checkpoints and open acceptance gates. Human browser acceptance, public hosting and publication remain separate from local verification.
