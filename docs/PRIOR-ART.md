# Prior art and scope

This project is an integration PoC, not a new monitoring principle or a replacement for containment. Checked 15 December 2026.

## Reused capabilities

- [AgentSight repository](https://github.com/eunomia-bpf/agentsight) and [paper](https://arxiv.org/html/2508.02736v2): eBPF / TLS-boundary observation, system-event correlation and secondary-LLM semantic analysis already exist. The decoded legacy event format used here is based on [its analyzer](https://github.com/eunomia-bpf/agentsight/blob/master/script/llm_semantic_analyzer.py), not a claim that every current AgentSight output format is supported. Sensor code is neither copied nor reimplemented.
- [Inspect Sentinel](https://inspect.aisi.org.uk/sentinel.html): existing lifecycle hooks, monitoring-model role, observation logging and decision protocols. The Sentinel API is experimental. This PoC uses the configured monitor, rather than inventing a second provider connection or assuming access to AISI internal infrastructure.
- [Inspect's HTTP proxy example](https://github.com/UKGovernmentBEIS/inspect_ai/tree/main/examples/http_proxy) and [inspect-docker-auditor](https://github.com/seanjyu/inspect-docker-auditor) already demonstrate Inspect proxy interception. A new proxy is deliberately out of scope.

## Narrow addition

An evidence-ingestion and monitor adapter that joins externally supplied system observations with Inspect sample context, supplies them as untrusted evidence to a configured monitoring judge, and retains provenance in native observation logs. The sensor, judge model and protocol framework are upstream capabilities.

Direct web/GitHub searches for AgentSight + Inspect did not identify a ready-made adapter. This is a bounded search result, not proof of novelty or absence of private / unindexed implementations.

## Verification boundary

The repository must distinguish synthetic trace fixtures, scripted model outputs, real SDK execution and live sensor capture. A mock judge response demonstrates prompt/log plumbing only, never actual detection accuracy. A sample-level binding does not establish per-tool causal attribution. Existing approval, sandbox and network controls remain independent.

AgentSight's upstream semantic analyzer includes mock benign-result fallbacks when some provider dependencies, credentials or executions are unavailable. This adapter does not treat that analyzer's mock assessments as security validation. This is a source-inspected caveat, not an independently reproduced upstream vulnerability.
