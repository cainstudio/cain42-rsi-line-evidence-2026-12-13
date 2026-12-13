# Limitations and honest scope

**Status: AGI NOT ESTABLISHED · RSI EXPERIMENTAL · LEVEL E NOT ESTABLISHED.**

1. **Constructed domains.** Every result is on synthetic DSL families (A, B, C, D) with known
   generators, not on natural tasks. Transfer to real domains is untested.
2. **Delayed ground truth.** Repair/selection mechanisms assume the true labels of queried inputs
   are available after the fact. A label is modelled as one operation; real label cost may dominate.
3. **Same team, one host.** All verifiers are same-team. No unaffiliated researcher has re-run any
   study. External replications: 0. External scientific review: 0.
4. **Replay endpoints.** Several family-C studies (HO-62, SEQ-2) score a replay of the search
   (first fit not rejected). SEQ-3 validated this replay against a real `attempt_dsl` search on 96
   tasks (agreement 1.000), but not on every study or family.
5. **Small effects are unresolved.** SEQ-3 refutes a 26% advantage over the band-hinted battery but
   has little power for a ~6% difference (15 vs 16, p = 0.50). Do not read it as exact parity.
6. **Multiple comparisons.** Some studies report several preregistered tests; where Holm correction
   was applied it is stated in the report. Exploratory/post-hoc analyses are labelled as such and
   are not confirmatory.
7. **Metric overlap.** Early studies scored on truth sets that overlapped their batteries. HO-60B,
   LFS-1/2/3 and PGI-1/2 re-tested under disjoint or protected scoring; not every historical study
   has been re-scored.
8. **Compute accounting.** Operation counts include candidate checks and battery checks where
   stated. Selection cost is charged, but wall-clock and energy are not normalized.
9. **Cryptographic integrity is not truth.** A matching Merkle root proves the recorded bytes are
   unchanged. It does not prove the experiment was designed or executed correctly.
10. **No recursive-intelligence claim.** These are improvements to one evaluator component
    (the acceptance battery) and to the study of its priors. They are not a demonstrated
    improvement of the improvement process, and not evidence of AGI.
