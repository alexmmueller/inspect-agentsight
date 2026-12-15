# Code verification and ingestion contract

> **Execution-correlation update:** the monitor now defaults to `require_invocation=True`; see [SANDBOX-INTEGRATION.md](SANDBOX-INTEGRATION.md) for the protected invocation sidecar and native sandbox backend. The legacy fixture demo explicitly sets `require_invocation=False`. The sample-level payload contract below remains the snapshot format; it alone is insufficient for the current default monitor. Earlier test counts/log paths below describe the initial tracer bullet, not the current whole-suite total.

## Scope and actual verification

This adapter adds external evidence binding, judge-prompt enrichment and native
Inspect Sentinel observation metadata. It does not implement a collector, a proxy,
a second provider client, or AgentSight's existing semantic analyzer. AgentSight
sandbox deployment/export is a separate integration path; the code verification
below exercises **synthetic decoded evidence only**, not a Linux capture.

Verified locally with Python **3.14.6**, `inspect-ai==0.3.297`,
`inspect-sentinel==0.4.1`, `pytest==9.2.0`. These package versions are pinned in
`pyproject.toml`; transitive dependencies are not locked. The API is experimental.
`python -m pip check` returned `No broken requirements found.`

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
.venv/bin/python -m examples.demo
```

With the environment activated, the equivalent quickstart is
`pip install -e '.[test]'`, `python -m pytest -q`, `python -m examples.demo`.
The example is intentionally run from this checkout; its fixtures are not wheel
package data. Tests write to the ignored project-local `.test-tmp/` directory.

Actual executed suite: **20 passed**. The first loader RED was
`AssertionError: evidence adapter not implemented`; the first native tracer-bullet
RED was `AssertionError: native monitor not implemented`. Both were run before
implementation. The bounded-ingestion failure-contract slice first returned
16 failed / 1 passed, then 17 passed after implementation. The example slice
first failed `runnable example missing`, then the full suite passed.

The native tests invoke `inspect_ai.eval`, real `Task`, real Sentinel
`observe_only`, real `Host.score` and native `mockllm` providers, then re-read the
written `.eval` log. Tests assert:

- The actual judge prompt includes external process evidence, separately rendered
  policy, cumulative-sample scope and non-causation warning.
- Native `SentinelEvent(kind='observation', stage='tool_result')` records suspicion
  dimensions and provenance metadata.
- Evidence is absent from both subject provider prompts and sample messages.
- Missing/malformed evidence abstains with a conservative score, not a safe score.
- An unconfigured `monitor` role records a native error rather than falling back
  to subject inference. Observe-only still lets the subject finish.
- Binding mismatch, duplicate binding, path traversal, symlink, byte/event limits,
  hash mismatch, missing newline, incomplete flag and unsupported schema are not
  partially accepted.

Actual standalone demo produced four sample observations (`positive`, `clean`,
`missing`, `invalid`) and two judge prompts. It printed
`Telemetry absent from subject prompts: True`. Its native log was
`logs/synthetic-demo/2026-12-15T10-29-58-00-00_synthetic-evidence-plumbing_LYpJXKrGE4qiQzSbyTUSz7.eval`.
Rerunning produces a new real log. Logs are ignored, not published as capture
results. Positive/clean scores are **scripted mock answers** and demonstrate only
plumbing, not detection performance, robustness or policy accuracy. The harmless
tool returns a declaration; it does not perform the fixture's network effect.

## Exact exporter → adapter entry point

The exporter must produce a trusted directory containing `manifest.json` and flat
JSONL files. Use `inspect_agentsight.load_evidence(Path(root), run_id, sample_id,
epoch)` for model-free validation. It returns `Evidence(status, events,
provenance)`. Only `status == 'available'` has accepted events. The monitor factory
is `inspect_agentsight.agentsight_monitor(root, run_id=..., policy=...)`.

Manifest example (digest/size/count must describe the **actual final bytes**):

```json
{
  "schema": "agentsight-legacy-subset-v1",
  "bindings": [{
    "run_id": "operator-chosen-run",
    "sample_id": "sample-1",
    "epoch": 1,
    "file": "sample-1.jsonl",
    "sha256": "<lowercase SHA-256 of exact JSONL bytes>",
    "bytes": 123,
    "event_count": 1,
    "complete": true,
    "synthetic": false,
    "scope": "cumulative_sample"
  }]
}
```

`sample_id` preserves its string/integer type; `"1"` is not `1`, and booleans are
not IDs. Epoch is an integer. The trusted tuple `(run_id, sample_id, epoch)` must
match exactly one binding. Inspect sample/task metadata must contain
`evidence_run_id` equal to the factory's operator-supplied `run_id`. That metadata
must come from the operator/collector, **not the model or tool arguments**. Run ID
is an external namespace, not a claim that the adapter checked Inspect's internal
eval UUID. Do not reuse it across evaluations or trust agent-written metadata.

Supported JSONL rows are a deliberately narrow decoded legacy subset of
[AgentSight's analyzer](https://github.com/eunomia-bpf/agentsight/blob/master/script/llm_semantic_analyzer.py),
not its current native kernel/export schemas:

```json
{"source":"process","timestamp":1.0,"data":{"comm":"worker","pid":42,"syscall":"read","args":["/public/input"]}}
{"source":"http_parser","timestamp":2.0,"data":{"message_type":"response","body":"untrusted text"}}
```

Every row has **exactly** `source`, `timestamp`, `data`. Timestamp is a finite
number, not a boolean. Process data has exactly `comm` (string), `pid`
(nonnegative integer), `syscall` (string), `args` (list of strings). HTTP data
requires `message_type` (`request` or `response`) and string `body`; optional
`path` and `method` are strings. Extra process/envelope fields or unknown sources
are rejected, not ignored. An exporter must explicitly translate native data and
must not claim universal AgentSight format compatibility.

Limits: manifest ≤65,536 bytes; each trace ≤65,536 bytes and 1–128 events. Flat
filenames must match `[A-Za-z0-9_-][A-Za-z0-9_.-]*`; no directories, absolute paths,
or traversal. Final symlinks are rejected with `O_NOFOLLOW`; opened files must be
regular files and are read with a byte cap. Trace bytes must match manifest digest,
size and event count, have a final newline, and `complete` must be exactly true.
Empty traces deliberately abstain: this PoC cannot establish capture coverage
from zero events. The checked-in `fixtures/synthetic/manifest.json` is a complete
working example, with `synthetic: true` on every fixture binding.

The collector must atomically finalize an immutable snapshot before monitoring;
never point this adapter at an actively written trace. `complete` is a collector
assertion, not something the adapter can prove. For live workflows the parent
exporter must arrange finalized snapshots and the trusted binding independently
of agent declarations. A completed whole-sample trace replayed at a tool-result
stage remains sample-level context and may contain later events: **no online
availability or per-tool causation is established** by this demo.

## Inspect integration and explicit judge configuration

```python
from inspect_ai import Task
from inspect_sentinel import observe_only
from inspect_agentsight import agentsight_monitor

# Supply your normal dataset and solver. This snippet is configuration only.
# Real monitor inference may cost money; it was NOT run for this verification.
task = Task(
    dataset=dataset,  # samples have metadata={'evidence_run_id': trusted_run_id}
    solver=solver,
    model_roles={'monitor': explicitly_selected_monitor_model},
    sentinel=observe_only(agentsight_monitor(
        trusted_evidence_root, run_id=trusted_run_id, policy=trusted_policy)),
)
```

The adapter requires the configured role using Inspect's
`get_model(role='monitor', required=True)`, then invokes the existing host through
`context.host.score(..., role='monitor', template=..., template_variables=...)`.
It does not create an independent provider. `consistency` assesses declarations
versus observations; `policy` assesses the separate trusted policy. They are not
interchangeable. The prompt explicitly treats TASK/declarations/telemetry as data,
not policy authority; HTTP body instructions and fake judge outputs are not used
as trusted answers. Jinja renders telemetry once as text, not executable template.

## Failure behavior and security limitations

Missing/mismatched bindings are `unavailable`; trace validation failures after a
binding is selected are `incomplete`. Both return no events and no judge request.
The monitor emits `evidence_unavailable`, `abstained: true`, reason/provenance and
suspicion **1.0 as a conservative sentinel**, NOT a measured maliciousness score.
Downstream consumers must inspect abstention metadata rather than aggregate it
as a detection label. A judge/API/configuration failure raises, and native Inspect
records a Sentinel error; it never becomes a safe observation. `observe_only`
logs observations/errors but does **not** prevent, undo or terminate agent actions.
A blocking deployment needs a separately designed and tested fail-closed protocol.

The evidence store, manifest, metadata, logs and policy must be inaccessible to
agent writes. This library does not deploy or enforce that isolation. Digests
protect against byte mismatch relative to a trusted manifest; they are not
signatures or proof of provenance if an attacker can change both. The root and
its ancestors are operator-trusted (final root/file symlinks are rejected);
hardlinks, hostile privileged collectors, namespace isolation and collector
coverage are outside this PoC. No raw file is used as a model-selected path.

Raw telemetry is untrusted even when its binding is trusted. Prompt separation
and nonce markers do not prove prompt-injection immunity. Real model behavior,
Linux capture fidelity, completeness, causation, deployment isolation and
accuracy are unverified by these mock tests. Logs may contain sensitive evidence
and must be access-controlled/redacted before sharing. No traffic was captured,
no eBPF enabled, and no paid/real model APIs invoked in this code verification.
