# Next ten engineering hours

This is a technical planning outline, not presentation narration. The objective is to test whether independently observed execution evidence improves an Inspect monitoring judge, not to claim that the prototype prevents sandbox escape.

| Time | Work | Concrete output |
|---|---|---|
| 1 hour | Reproduce the live path on a fresh sandbox; close or explicitly document any gap left by the initial PoC. Verify actual tool/execution identity, source events and evidence delivered to the judge. | One independently checked end-to-end trace, or an explicit blocking result. |
| 2 hours | Stress the execution correlation with sequential calls, child processes, delayed events and an overlapping-workload control. Leave ambiguous observations unassigned rather than forcing attribution. | Small correlation test set with expected ownership and explicit unsupported cases. |
| 4 hours | Run a paired comparison on a small fixed set of benign labeled workloads: same configured judge and recorded executions, transcript-only versus transcript plus kernel observations. Include ordinary legitimate child activity as negative controls and public-marker side effects omitted from returned output as positive controls. Keep ground-truth labels out of the judge input. | Missed discrepancies, false alarms, abstentions, latency and additional model cost; record failures and negative results. Requires separately approved model access/budget. |
| 2 hours | Inject missing/truncated/late evidence and sensor failure. Verify evidence/config isolation and test escalation/termination semantics without claiming rollback or stopping every background descendant. | Tested availability/failure behavior and a clear operator response policy. |
| 1 hour | Freeze versions, commands and public-data test artifacts; document findings and obtain a focused review if a maintainer is available. | Reproducible run instructions, limitations and a short evidence report. |

Total: **10 hours**. If the initial live path remains blocked, stop expansion and report that dependency rather than claiming later comparisons are ready.

## Resources

- One isolated Linux VM with Docker and supported eBPF/BTF, no private workloads or credentials in the agent environment.
- An explicitly selected monitoring model and a small approved inference budget. No GPU is necessary for hosted-model calls.
- Ideally a focused review from an Inspect or AgentSight maintainer, especially on lifecycle hooks, attribution and collector permissions.

## Decision at the end

Does external evidence expose correctly attributed discrepancies that the same judge misses from the transcript alone, and at what false-alarm, abstention, latency and cost trade-off? If not, report the negative result and identify whether collection, correlation or judging is the limiting component. Do not equate a successful plumbing demo with validated detection or prevention.
