# Shared Distributed Systems Ontology & Argument Schemes

- **Type:** Service
- **Type:** Engineer
- **Type:** Domain
- **Entity checkout:** Service
- **Entities (Engineer):** dr_chen, prof_kumar
- **Entity distributed_systems:** Domain

## Namespace: Core

- **Linearizable(s: Service):** Service {s} enforces linearizable reads and writes.
- **PartitionTolerant(s: Service):** Service {s} operates across network partitions.
- **TotalAvailability(s: Service):** Service {s} maintains 100% write availability on every partition.
  - **Not:** Service {s} cannot maintain 100% write availability on every partition.

- **ChooseStrongConsistency(s: Service):** Service {s} should adopt strong (Raft/quorum) consistency.
  - **Not:** Service {s} should not adopt strong (Raft/quorum) consistency.

- **ChooseEventualConsistency(s: Service):** Service {s} should adopt eventual consistency with CRDTs.
- **Contrary:** ChooseStrongConsistency(checkout) vs ChooseEventualConsistency(checkout) — Strong and eventual consistency are mutually exclusive primary modes.

- **LowP99Latency(s: Service):** Service {s} meets the <25ms p99 cross-region latency target.
- **HighWriteConflictRate(s: Service):** Service {s} has high concurrent write conflicts on shared inventory.
- **PreventsDoubleCharge(s: Service):** Service {s} strictly prevents double-charging customers.
- **HighReadRatio(s: Service):** Service {s} workload is >90% read-heavy.
- **NeedsConsensusOrCache(s: Service):** Service {s} requires either consensus coordination or read caching.

- **HasExpertise(e: Engineer, d: Domain):** {e} is a recognized expert in {d}.
- **Asserts(e: Engineer, c: Prop):** {e} asserts that: {c}.
- **InDomain(c: Prop, d: Domain):** Claim ({c}) falls within {d}.
- **BiasedSource(e: Engineer):** {e} has a financial or organizational conflict of interest.
- **PeerDisagreement(c: Prop):** Domain peers hold substantial disagreement on ({c}).

- **BenefitExceedsCost(c: Prop):** Expected reliability/revenue benefits exceed operational cost for ({c}).
- **RiskMitigated(c: Prop):** Key failure modes of ({c}) have verified mitigations.
- **UnmodeledTailRisk(c: Prop):** Unmodeled catastrophic tail risk undermines cost-benefit for ({c}).

- **P99Under25MsMeasured(s: Service):** Canary benchmark measured p99 <= 25ms under quorum for {s}.
- **CrossRegionRttAbove40Ms(s: Service):** Cross-region network RTT exceeds 40ms for {s}.
- **BenchmarkUnrepresentative(s: Service):** Canary benchmark excluded cross-region WAN jitter for {s}.

### Rule: CapPrecludesTotalAvail(s: Service) [strict]
- **If:** Linearizable(s), PartitionTolerant(s)
- **Then:** !TotalAvailability(s)
- **Summary:** By the CAP theorem, linearizability under partitions precludes 100% write availability.

### Rule: ReadsNeedCacheRule(s: Service) [defeasible]
- **If:** HighReadRatio(s)
- **Then:** NeedsConsensusOrCache(s)
- **Summary:** Read-heavy services rely on read caching.

### Rule: WritesNeedConsensusRule(s: Service) [defeasible]
- **If:** !HighReadRatio(s)
- **Then:** NeedsConsensusOrCache(s)
- **Summary:** Write-heavy services rely on consensus coordination.

### Rule: ConflictFavorsStrong(s: Service) [defeasible]
- **If:** HighWriteConflictRate(s), PreventsDoubleCharge(s)
- **Then:** ChooseStrongConsistency(s)
- **Summary:** High write contention with financial correctness favors strong consistency.

### Rule: RttBreaksQuorumLatency(s: Service) [defeasible]
- **If:** CrossRegionRttAbove40Ms(s)
- **Then:** !LowP99Latency(s)
- **Summary:** Cross-region RTT > 40ms makes single-round quorum p99 < 25ms unattainable.

### Rule: CanaryImpliesLowP99(s: Service) [defeasible]
- **If:** P99Under25MsMeasured(s)
- **Then:** LowP99Latency(s)
- **Summary:** Canary p99 measurement under 25ms indicates low production latency.

## Namespace: Schemes

### Scheme: ExpertOpinion(e: Engineer, d: Domain, c: Prop) -> c
- **Summary:** Argument from expert opinion of {e} in {d}.
- **Confidence:** 0.80
- **Premises:** Core.HasExpertise(e, d), Core.Asserts(e, c), Core.InDomain(c, d)
- **Critical Questions:**
  - **BiasCheck** (Core.BiasedSource(e)): Does {e} have a conflict of interest?
  - **ConsensusCheck** (Core.PeerDisagreement(c)): Do peers in {d} substantially disagree?

### Scheme: CostBenefit(c: Prop) -> c
- **Summary:** Cost-benefit argument favoring ({c}).
- **Confidence:** 0.85
- **Premises:** Core.BenefitExceedsCost(c), Core.RiskMitigated(c)
- **Critical Questions:**
  - **TailRisk** (Core.UnmodeledTailRisk(c)): Is there an unmodeled catastrophic tail risk?
