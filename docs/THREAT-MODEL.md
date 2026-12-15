# Scope, trust boundaries and limitations

## Purpose

Give an Inspect monitoring judge an independent view of observable execution effects, in addition to the agent transcript. This is defence in depth, not a substitute for approval policy, filesystem/network restrictions or an appropriate sandbox.

## Trust model

- **Agent and its text: untrusted.** Claimed intentions, command output, filenames, argument strings, network content and trace payload text can all contain instructions aimed at a judge. Treat them as evidence, not policy or operator consent. Prompt separation reduces risk; it does not prove prompt-injection immunity.
- **Operator configuration and binding: trusted.** The evaluation operator/collector must bind the evidence file to the correct run, sample and epoch. The agent must not choose, rewrite or mount this evidence store. A valid JSON manifest or matching hash is not independent proof that the collector is honest.
- **Kernel/sensor: conditionally trusted.** Target deployment requires operator control of a supported Linux execution host. A host eBPF collector is outside the agent container, not outside the machine's kernel trust boundary. A compromised kernel can invalidate its evidence.
- **Judge: fallible.** It may misinterpret observations or follow hostile content despite safeguards. Trace completeness, consistency with a statement and compliance with policy are different properties.
- **Decision protocol: separate.** A monitor reports an assessment. A Sentinel protocol decides whether to act. Observe-only logging is not a fail-closed enforcement configuration.

## Provenance is not causation

The initial PoC binds evidence at sample level. This does not prove that a particular tool call caused an event. Shared containers, concurrent samples, PID reuse, PID namespaces, clock differences, tool boundaries and background children make fine-grained correlation a separate engineering problem. Timestamp adjacency alone is insufficient.

## Verification boundary

The fixture demo is a controlled plumbing test:

1. An Inspect task executes a harmless tool and scripted subject-model responses.
2. The adapter supplies a synthetic, externally held trace to the monitor.
3. Scripted monitor-model responses exercise the real Sentinel observation/log path.

This verifies SDK wiring and evidence visibility, not model-generated misbehavior, actual kernel capture, monitor accuracy, causal attribution or incident prevention. Synthetic observations must never be reported as captured telemetry. The externally supplied trace-file contract is not an implemented live collector.

Static fixture/replay files can contain observations from a completed sample. A live implementation must enforce collection watermarks and per-step time bounds to avoid giving a judge future evidence. No live-monitoring claim follows from reading a complete replay file.

## Timing and containment

The initial hook is after tool execution. It can expose evidence for review and potentially stop later activity if an appropriate protocol is configured. It cannot undo completed effects. A synchronous check at an Inspect lifecycle boundary is not synchronous interception of every syscall. Background processes may continue outside that boundary; halting a sample is not a verified guarantee of killing every descendant or isolating a host.

## Missing evidence

A missing, invalid, oversized, truncated or unsupported trace is a monitoring-availability problem, not evidence of benign behavior. Operators must decide whether to pause/escalate/fail closed. Absence of an event cannot establish that an action did not occur without adequate sensor coverage and loss accounting.

## Data handling

Real traces may contain credentials, personal information, source code and network payloads. Before using a real monitor provider, establish redaction, data-residency/retention policy, encrypted transport, least-privilege storage and bounded prompt sizes. Inspect logs may themselves retain the evidence sent to the judge. This public repository contains only synthetic examples; do not commit real traces, evaluation logs, secrets or local environments.

## Compatibility

The PoC targets an explicitly documented decoded legacy AgentSight event subset, not raw eBPF records or every current exporter. Sentinel is experimental; use the tested dependency pins. No external proxy is deployed by this project, and TLS capture is not active man-in-the-middle inspection.

## Next validation work

- Capture benign test activity on an isolated Linux execution host using a pinned AgentSight build; establish the actual export schema and losses.
- Verify operator-side run/sample/epoch and process/cgroup bindings; test concurrent samples, PID reuse, delayed events and background children.
- Run a separately authorized judge comparison on the same labeled traces, with and without telemetry. Measure false positives, missed discrepancies, uncertainty, additional cost and latency; keep test labels out of the judge input.
- Test sensor failure, malformed/hostile payloads and coverage gaps before enabling any termination protocol.
- Independently verify shutdown/quarantine semantics before claiming prevention.
