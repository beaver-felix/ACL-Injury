# Daily Kanban flow reviews / handoff (ICT)
Not Scrum sprints: keep flow and WIP; daily checkpoints are integration reviews. This file replaces multi-file sprint reports; live board owns task status. All dates planned, no results fabricated.

## Checkpoint index
| Date | Planned gate | Actual decision / evidence |
|---|---|---|
| 27/11 | G0 scope/contract/account freeze | pending |
| 28/11 | G1 parallel foundations + public health | pending |
| 29/11 | G2 real vertical slice | pending |
| 30/11 | G3 integration + safety gate | pending |
| 01/12 | G4 holdout + release candidate | pending |
| 02/12 | G4 freeze candidate + bundle | pending |
| 03/12 | G5 external smoke + submission receipt | pending |

## Copy once per date; no invented history
### YYYY-MM-DD, 19:00 ICT
- Goal / gate:
- A completed card IDs, PR/commit, actual verification:
- B completed card IDs, PR/commit, actual verification:
- C completed card IDs, PR/commit, actual verification:
- Integrated increment on main (commit, deployed revision, actual public smoke):
- Tests (commands, real pass/fail counts; not run if applicable):
- Blocked cards / exact dependency / owner / next action:
- Carryover vs deferred (P0/P1 and why):
- Gate verdict: accepted / partial / rejected (reason):
- Next day ready cards, risk, handoff:
- Decisions (only if changed, link contract PR):

### 2026-12-02 — consolidated A00–A04, B00–B04 and C00–C04

The branch reconciled multipart analysis and added shared MV3/web review, runtime hardening, CPU export and local evaluation. Compose and local real inference passed. Recall and FPR gates failed on the synthetic holdout. Browser manual acceptance, independent labels, public hosting and Member B release decision remain open. See [integration report](../docs/mvp-integration-report.md).

### 2026-12-03 — finalization B05

PR #3 was already merged in `0808f58`. The next main commit failed CI and Docker because of unresolved source conflict markers. The release branch recovered the reviewed PR #3 runtime. Local automated checks and open external gates are tracked in the [finalization matrix](../docs/finalization-matrix.md). The team still needs verified HTTPS hosting, independent Chrome acceptance and an authorized contest submission.
