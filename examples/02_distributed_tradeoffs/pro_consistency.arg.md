# Arguments Favoring Strong Consistency

- **Import:** core.arg.md

## Namespace: Consistency

- **Premise `Core.Linearizable(checkout)`** *(conceded, 95%, source: Payment Architecture RFC-04)*
- **Premise `Core.PartitionTolerant(checkout)`** *(axiom, source: Physical WAN failure model)*
- **Premise `Core.HighWriteConflictRate(checkout)`** *(empirical, 88%, source: Flash-sale write telemetry Q3-2026)*
- **Premise `Core.PreventsDoubleCharge(checkout)`** *(empirical, 96%, source: Formal TLA+ model & audit #19)*
- **Premise `Core.HasExpertise(dr_chen, distributed_systems)`** *(empirical, 92%, source: 15yr consensus systems track record)*
- **Premise `Core.Asserts(dr_chen, Core.ChooseStrongConsistency(checkout))`** *(empirical, 95%, source: Architecture review minutes 2026-11-02)*
- **Premise `Core.InDomain(Core.ChooseStrongConsistency(checkout), distributed_systems)`** *(conceded, 1.0, source: Scope definition)*

### Argument: CapLimitsAvailability -> !Core.TotalAvailability(checkout)
- h_lin: Core.Linearizable(checkout)
- h_part: Core.PartitionTolerant(checkout)
- assume h_avail: Core.TotalAvailability(checkout)
  - derive h_contra: !Core.TotalAvailability(checkout) by Core.CapPrecludesTotalAvail(checkout) from h_lin, h_part
  - contradiction: h_avail, h_contra

### Argument: CoordinationNeededEitherWay -> Core.NeedsConsensusOrCache(checkout)
- cases: Core.HighReadRatio(checkout)
  - case h_read: Core.HighReadRatio(checkout) -> by Core.ReadsNeedCacheRule(checkout) from h_read
  - case h_write: !Core.HighReadRatio(checkout) -> by Core.WritesNeedConsensusRule(checkout) from h_write

### Argument: CorrectnessFavorsStrong -> Core.ChooseStrongConsistency(checkout)
- h_conf: Core.HighWriteConflictRate(checkout)
- h_nodup: Core.PreventsDoubleCharge(checkout)
- by: Core.ConflictFavorsStrong(checkout) from h_conf, h_nodup

- **Premise `Core.P99Under25MsMeasured(checkout)`** *(empirical, 70%, source: Initial canary dashboard run #102)*

### Argument: CanaryClaimsLowLatency -> Core.LowP99Latency(checkout)
- **By:** Core.CanaryImpliesLowP99(checkout) from Core.P99Under25MsMeasured(checkout)

### Argument: DrChenSupportsStrong -> Core.ChooseStrongConsistency(checkout)
- **By:** Schemes.ExpertOpinion(dr_chen, distributed_systems, Core.ChooseStrongConsistency(checkout)) from Core.HasExpertise(dr_chen, distributed_systems), Core.Asserts(dr_chen, Core.ChooseStrongConsistency(checkout)), Core.InDomain(Core.ChooseStrongConsistency(checkout), distributed_systems)
