# Current state

Remote `main` at `03c50710d6c40ae58b93e1dbff7010c663298068` was integrated in merge `eecca492398971c48634819be6d7565e812bfe4a`. The consolidated candidate is on `feat/mvp-integration`, pending Member B's review. PR #1 merged the original contract foundation and PR #2 merged the UX prototype. Baseline CI and Docker ran successfully on main.

The runtime uses the Go control plane and Vision Gateway, a Python ONNX sidecar with configurable OCR, DuckDB for accounts and gateway configuration, and one scan interface shared by the MV3 popup and browser demo. The candidate uses the [multipart contract](api-contracts.md). The earlier JSON schemas and fixture tests document the original proposal.

Consult the [integration report](mvp-integration-report.md) for evidence, review criteria, local checkpoints and open acceptance gates. Human browser acceptance, public hosting and publication remain separate from local verification.

Historical C04 candidate results follow. Member B authorized an AI-labeled preliminary C04 benchmark. Candidate `16ab65d` uses Tesseract Vietnamese/English in Compose and an updated MiniLM head. The frozen preliminary run returned recall 77.78%, FPR 16.67%, p95 495.31 ms and 18/18 schema-valid responses. At `435be02`, a second fresh 18-case preliminary run produced recall 77.78%, FPR 0%, abstention 5.56%, p95 438.92 ms and 18/18 schema-valid responses. The historical candidate missed the 80% recall target. Independent human labeling, public hosting and production CI remain pending. See the [preliminary evaluation](../../evaluation/README.md).

The upstream branch uses pinned GLiClass and SigLIP 2 FP32 with Tesseract. A local CPU export and Compose warmup succeeded. Model-bundle identity and digests are checked at startup. The final matched run on 18 previously exposed cases produced TP/FP/FN/TN 9/1/0/5, recall 100%, FPR 16.67%, one UNKNOWN and p95 777.03 ms. The data is synthetic with no independent human labels.

The final targeted review corrected double image normalization, consent-dependent surface selection and effective destination retry semantics. The existing ONNX artifacts are reused with their proper ImageNet input boundary. Matched C04 counts remain 9/1/0/5 with p95 637.49 ms. Parity and real OTP endpoint evidence are in evaluation/. Final human review and public deployment acceptance remain pending.

Final popup hotfix makes captured tab surface webpage independently of hostname opt-in, while pasted messages stay chat. CI requires deterministic preprocessing, destination and actual popup regression suites. Member B authorized merging PR #3 after mandatory checks pass. Post-merge SHA and CI evidence are recorded in PR #3. Manual/public deployment acceptance remains pending.
