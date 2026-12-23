# Arguments Favoring Low Latency & Eventual Consistency

- **Import:** core.arg.md

## Namespace: Latency

- **Premise `Core.CrossRegionRttAbove40Ms(checkout)`** *(empirical, 93%, source: US-EU-APAC synthetic probe median 48ms)*
- **Premise `Core.BenefitExceedsCost(Core.ChooseEventualConsistency(checkout))`** *(empirical, 82%, source: Cart abandonment elasticity study (20ms -> +1.8% conversion))*
- **Premise `Core.RiskMitigated(Core.ChooseEventualConsistency(checkout))`** *(empirical, 84%, source: Idempotency-key ledger reconciliation design)*
- **Premise `Core.PeerDisagreement(Core.ChooseStrongConsistency(checkout))`** *(empirical, 80%, source: External reviewer panel split 3-2 on quorum viability)*

### Argument: PeersDisagreeWithChen -> Core.PeerDisagreement(Core.ChooseStrongConsistency(checkout))
- h_dis: Core.PeerDisagreement(Core.ChooseStrongConsistency(checkout))
- conclude: h_dis

### Argument: WanBreaksQuorumSla -> !Core.LowP99Latency(checkout)
- **By:** Core.RttBreaksQuorumLatency(checkout) from Core.CrossRegionRttAbove40Ms(checkout)

### Argument: CostBenefitEventual -> Core.ChooseEventualConsistency(checkout)
- **By:** Schemes.CostBenefit(Core.ChooseEventualConsistency(checkout)) from Core.BenefitExceedsCost(Core.ChooseEventualConsistency(checkout)), Core.RiskMitigated(Core.ChooseEventualConsistency(checkout))

- **Premise `Core.BenchmarkUnrepresentative(checkout)`** *(empirical, 91%, source: SRE postmortem: canary ran single-AZ loopback)*

### Undercutter: CanaryUndercutter (against Consistency.CanaryClaimsLowLatency)
- Core.BenchmarkUnrepresentative(checkout)
