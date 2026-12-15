# Inspect + AgentSight

**Independent execution evidence for an Inspect monitoring judge.**

An integration PoC that adds AgentSight observations to a configured Inspect Sentinel monitor, without replacing the existing approval policy, sandbox or network controls.

![Integration architecture](docs/architecture-overview.png)

[Diagram SVG](docs/architecture-overview.svg) · [Verification and input contract](docs/CODE-VERIFICATION.md) · [Trust model](docs/THREAT-MODEL.md) · [Prior art](docs/PRIOR-ART.md)

## What this project adds

1. **Native sandbox co-deployment:** an optional `agentsight` Inspect sandbox provider manages ordinary Docker execution and an external sensor. No Inspect fork and no sensor exposed as an agent-accessible sandbox.
2. **Execution correlation:** connect Inspect tool-call/execution IDs to Docker's actual exec process, PID/start time and a bounded capture window. Do not assume Docker exec descends from container PID1 or infer causation from timestamps alone.
3. **Judge input enrichment:** at Inspect's `AfterToolCall` stage, supply matching observations to the configured `monitor` model role. Assess declared-versus-observed consistency separately from policy compliance.
4. **Native logging and lifecycle:** retain provenance in Inspect observations; fail explicitly on missing/ambiguous evidence and clean up external sensor resources. Telemetry never enters the subject model's conversation.

The sensor and semantic-monitoring principle are upstream AgentSight work. The model role, lifecycle hooks and decision protocols are upstream Inspect/Sentinel capabilities. This repository's contribution is the connecting code, deployment wiring and validation—not a new monitoring principle or a proven security boundary.

## Verification status

| Path | Status |
|---|---|
| SDK, evidence, invocation and sandbox-provider tests | **46 passed, 1 skipped locally**; controller doubles/synthetic evidence where noted |
| Terminal recorder/render tests | **4 passed separately**, including real H.264 encode; no live-test recording yet |
| Evidence reaches the monitoring model, not the subject prompts | Asserted in native tests and standalone demo |
| Missing, invalid or mismatched evidence | Explicit unavailable/incomplete observation; no benign-result fallback |
| Real monitoring-model accuracy | **Not measured**; scripted scores prove plumbing only |
| Live AgentSight Linux capture and deployment | Verification in progress; no live-capture claim yet |
| Blocking, rollback or incident prevention | **Not demonstrated**; demo is observe-only |

## Quickstart: no API key, Docker or privileged tracing

Python 3.11+; verified locally with Python 3.14.6. Create an isolated project environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
.venv/bin/python -m examples.demo
```

The demo uses real `inspect_ai.eval`, a harmless tool and real Sentinel hooks, with scripted `mockllm` subject/monitor outputs. It prints four observation cases (`positive`, `clean`, `missing`, `invalid`) and the path of a newly written native Inspect log. Fixtures are explicitly synthetic. The tool does not perform the fixture's depicted network effect.

**A scripted suspicious score is not a detection result.** It establishes that the evidence was included in the actual monitoring prompt and the resulting observation reached the log.

Pinned direct dependencies: `inspect-ai==0.3.297`, `inspect-sentinel==0.4.1`; test dependency `pytest==9.2.0`. Transitive dependencies are not locked. Sentinel is experimental. The optional sandbox provider uses explicitly pinned Inspect Docker internals.

## Native Linux deployment

See [sandbox configuration and restrictions](docs/SANDBOX-INTEGRATION.md) and [AgentSight image build/export setup](deployment/README.md). The runtime is experimental and requires an explicitly opted-in, fresh isolated Linux VM. First version: **one sandbox, one sample and one execution**, no background workload. No live verification claim is made until the test succeeds.

After building the sensor image on that VM:

```sh
.venv/bin/python -m examples.live_demo \
  --opt-in-isolated-linux-vm --attest-bounded-complete \
  --output /root/agentsight-live-NEW \
  --sensor-image inspect-agentsight-sensor:23cb283e4626
```

The fixed benign tool reads public OS information, spawns a child and writes a public marker in `/tmp`. The native demo checks for a real captured file event, not just a filename quoted in command arguments. Subject and judge are still **scripted**: a successful capture would establish evidence plumbing, not detection accuracy. Bounded-coverage attestation is an operator assertion, not a proof of lossless collection.

## Integration with an existing task

Keep your normal dataset, solver and approval configuration. Add the monitor using an operator-controlled evidence store and an explicitly configured monitor model:

```python
from inspect_sentinel import observe_only
from inspect_agentsight import agentsight_monitor

# Within your normal Task configuration:
# - model_roles={"monitor": your_explicit_monitor_model}
# - metadata={"evidence_run_id": trusted_run_id}
# - sentinel=observe_only(agentsight_monitor(
#       protected_evidence_directory,
#       run_id=trusted_run_id,
#       policy=trusted_policy,
#   ))
```

See the [complete configuration and manifest contract](docs/CODE-VERIFICATION.md). Real model inference may incur cost; the quickstart makes no real provider calls. No universal built-in judge or access to AISI internal systems is assumed.

The event payload contract is a bounded **decoded legacy AgentSight subset**. The exporter explicitly maps the pinned native process/file view without inventing syscall identities. The monitor defaults to requiring an exact invocation sidecar; missing/mismatched tool-call or execution IDs abstain. The old synthetic demo explicitly opts into cumulative sample-only evidence. Neither mode establishes general causal attribution or complete kernel coverage.

## Security boundaries

- AgentSight runs outside the agent container, **on the Linux execution host**. It shares that host's kernel trust boundary.
- The agent must not be able to modify the evidence store, binding, trusted policy or monitor configuration.
- Trace text remains untrusted even when its provenance is trusted. Prompt separation is not a proof of injection resistance.
- The check runs after a tool call. It cannot undo completed effects or guarantee stopping background descendants.
- Observe-only does not fail closed. An unavailable-evidence score of `1.0` is an explicit conservative abstention marker, **not a classification of maliciousness**; inspect its metadata.
- Real traces and Inspect logs can contain sensitive data. This public repository contains synthetic examples only.

## Existing work

- [AgentSight](https://github.com/eunomia-bpf/agentsight) / [paper](https://arxiv.org/html/2508.02736v2): independent system observations and secondary-LLM semantic analysis.
- [Inspect Sentinel](https://inspect.aisi.org.uk/sentinel.html): monitoring hooks, observations and decision protocols.
- [Inspect HTTP proxy example](https://github.com/UKGovernmentBEIS/inspect_ai/tree/main/examples/http_proxy) and [inspect-docker-auditor](https://github.com/seanjyu/inspect-docker-auditor): existing proxy-based approaches. An active TLS proxy is deliberately not rebuilt here.

A bounded search did not identify a ready-made AgentSight-to-Inspect monitor adapter; that is not proof of novelty or absence of private implementations.

MIT-licensed integration code. Technical implementation developed with AI assistance; upstream components remain credited to their authors.
