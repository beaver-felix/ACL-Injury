# Decision log — cross-lane changes only
Owner B; B makes final cross-lane and contract decisions after compatibility verification. Append approved/rejected/deferred decisions only when there is real evidence. This is rationale/history, not an alternative source of truth. Current rules remain in owning docs/contract files. No record of a decision means no implied authorization.

## Template (copy only when necessary)
### D-YYYYMMDD-NN — <short title>
- Time ICT / status: proposed | approved | rejected | deferred | superseded
- Trigger/task/PR:
- Decision and reason (one paragraph):
- Alternatives and trade-off:
- Producer/consumers affected; compatibility evidence / B authorization (link):
- Contract version before → after (or unchanged):
- Canonical doc/schema/code/test update links:
- Migration, rollback or deadline impact:
- Supersedes / follow-up owner if needed:

### D-20261128-01 — Centralized integration governance
- Time ICT / status: 2026-11-28 / approved
- Trigger/task/PR: explicit project-owner authorization in B00 governance update; PR #1
- Decision and reason: Member B (`KwanTheAsian`) is the sole integration decision-maker, primary reviewer, contract governor and merge coordinator. Cross-member peer approval is not mandatory. A/C own implementation, tests, completion reports and finding resolution. B-authored PRs require a separate read-only AI review report plus mandatory checks before human B may authorize integration; AI never approves or merges and the report is not independent human approval.
- Alternatives and trade-off: mandatory cross-member approval was replaced to reduce coordination overhead; centralized authority increases reliance on B, mitigated by CI, explicit acceptance evidence, read-only AI review for B-authored work and post-merge verification.
- Producer/consumers affected; authorization: all A/B/C lanes; project owner explicitly authorized this governance change.
- Contract version before → after: unchanged; technical API/AI contracts unchanged.
- Canonical doc/schema/code/test update links: governance docs, Kanban/CSV, PR template and governance consistency checks in PR #1; no schema change.
- Migration, rollback or deadline impact: existing and future PRs use B review/authorization; no task ID, estimate, dependency or deadline change.
- Supersedes / follow-up owner if needed: supersedes mandatory peer/independent approval wording; B maintains governance consistency.

### D-20261202-01 — Consolidated MVP runtime

The consolidated branch follows the Go/DuckDB and ONNX architecture merged in `293304e`. The multipart route remains the shared boundary. The control plane signs browser analysis requests upstream, including extension requests, so the browser demo and extension can operate without accounts. Existing authenticated discovery remains available for direct API clients. The extension now uses explicit review and a temporary active-tab grant. Its verification gate asks before transmitting an action label and leaves reactivation to the user. The original proposed API and model prompt remain as historical references. Member B owns final contract and release acceptance.

### D-20261202-02 — Preliminary C04 benchmark

Member B authorized a fresh 18-case synthetic benchmark with AI-generated labels to proceed within the contest timeline. Freeze the dataset, evidence criteria, model, policy and protocol before the first run. Report it as preliminary. Two independent human annotations remain pending manual validation and do not block further implementation. See the [frozen protocol](../../evaluation/preliminary-protocol.md).

### D-20261202-03 — Integrate upstream model switch

Use the upstream GLiClass and SigLIP 2 architectures with pinned upstream revisions and a new bundle directory. Validate model identity, checksums and ONNX signatures during startup. Preserve Tesseract, fixture opt-in, text-only transport, consent-first extension and existing infrastructure security. Use upstream host context only if provided explicitly and keep scoped ad evidence separate from persistent page risk. The previous model and C04 measurements are historical; run a matched comparison on the exposed set and identify it as such.

### D-20261202-04 — Targeted review remediation

The reviewed head ecf045b had a double-normalization mismatch, hostname-dependent warning loss and relative destination permit drift. Restore the ImageNet ONNX input contract with the existing graph, retain explicit surface independent of optional host consent, and resolve destinations using effective DOM navigation properties. Model files remain byte-identical. Reuse C04 only as a matched regression.

### D-20261203-01 — Recover the contest runtime

The post-merge `70aff16` tune commit contains unresolved conflict markers in five source files. Its proposed model export options also diverge from the pinned FP32 validation boundary. On the finalization branch, restore the seven files changed by that commit as one coherent runtime from the reviewed merge of PR #3. Keep the tune commit in main history for separate review. This preserves the multipart contract, popup consent behavior and the scope of the C04 matched evidence.
