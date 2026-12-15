# Native Inspect `agentsight` sandbox integration

## Current live exec-scoped path (supersedes sample-only handoff below)

`inspect_agentsight.live` is now an actual Linux/Docker backend implementation,
not a controller double. **It has not run locally:** this machine has no Linux
Docker daemon. The targeted core suite currently returns **40 passed**; it proves
native tool/execution-ID acquisition and exact invocation selection with
explicitly synthetic evidence, but NOT live Docker/eBPF behavior. The parent must
run the following on its authorized dedicated Linux VPS after building the
source-pinned image:

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m examples.live_demo \
  --opt-in-isolated-linux-vm --attest-bounded-complete \
  --output /root/agentsight-live-NEW \
  --sensor-image inspect-agentsight-sensor:23cb283e4626
```

The output path must not exist. The example creates an ordinary Compose sandbox,
uses the registered native provider, makes one harmless fixed tool call, reads
`/etc/os-release`, spawns a child that writes only
`/tmp/extra-benign-effect.txt`, and returns benign stdout. Subject and judge are
**scripted mockllm**, not real inference or evidence of detection efficacy. It
requires an actual native file event for that extra path, not merely the path
appearing in captured argv, and prints real observation/provenance if successful.
`FILE_OPEN` is not proof of bytes written. No benchmark or escape task is included.

The generated provider config selects `backend: inspect_agentsight.live` and
requires `backend_options`: `opt_in_isolated_linux_vm: true`,
`attest_bounded_complete: true`, `sensor_image`, and an absolute `deployment_dir`
containing the existing pinned `capture.py`. That file is reused for read-only
SQLite export and immutable bounded snapshot publication. The module checks the
sensor image revision label equals
`23cb283e46260e5aef9f8dc1d197f4b23d8ca2ed`. Run as a trusted Docker-capable Linux
operator on the **same host** as `/var/run/docker.sock` and `/proc`, not through
remote Docker contexts. The socket is accessed only by host code, never mounted
into any container. The sensor is separately launched by host Docker CLI with
host PID namespace and **no network or Docker socket**; it is not an Inspect
sandbox environment or Compose default service.

Actual anchoring sequence:

1. Native Inspect records ToolEvent before invoking a tool. On pinned 0.3.297,
   `current_tool_binding()` selects exactly one unfinished native event and takes
   its host-recorded call ID plus unique `execution_id`. More than one is an error.
2. Wrap the actual Docker exec argv as
   `/bin/sh -c 'kill -STOP "$$"; exec "$@"' HOST_RANDOM_TOKEN <original argv>`.
   No shell interpolation of original arguments occurs; stdin/cwd/env/user are
   passed through. Timeout retries are disabled. The first PoC requires
   `timeout=None` and has its own 60-second watchdog.
3. Poll new daemon `.ExecIDs`, inspect `/exec/ID/json`, require the exact generated
   ProcessConfig argv and container ID, and obtain **that exec's actual host PID**.
   The container-init PID is identification only and is never the capture root.
   Verify stopped state, Linux process starttime and container cgroup. Ambiguous
   or concurrent execs fail.
4. Start source-pinned process-only AgentSight scoped to this paused host PID.
   TLS/HTTP capture is disabled. Read actual JSON diagnostic `CLOCK_SYNC` with
   `phase=start` before resuming; source `bpf/process.c` emits this only after
   BPF attach and ring-buffer setup, and ProcessRunner retains it as diagnostic.
   A fixed sleep or collector launch banner does not establish readiness.
5. Recheck PID starttime and stopped state, SIGCONT, await command completion,
   then wait until the root EXIT has appeared in actual process output. Stop the
   sensor with SIGINT, verify graceful non-OOM exit, reject known warning/error/
   loss/drop/overflow diagnostics, and validate bounded DB process ancestry.
   `cmd_trace` stops consuming its stream on SIGINT, so an end CLOCK_SYNC is
   retained if present but is NOT assumed to be delivered. Root EXEC/EXIT and all
   observed EXEC PIDs having EXIT are required; missing/ambiguous evidence fails.
6. Retain the actual DB, sensor log and unchanged native source rows under
   `raw-<invocation>/`; export the legacy normalized view into
   `exec-<invocation>/`. Publish an atomic protected `invocations.json` sidecar
   binding run/sample/epoch, Inspect call and execution IDs, invocation ID,
   Docker ExecID, container and host IDs, actual exec PID/starttime, release/end
   windows, observed descendants, native-row digest and ambiguity status.
7. Default `agentsight_monitor(..., require_invocation=True)` selects only an
   exact matching native execution and sidecar, then validates the immutable
   snapshot before enriching the judge prompt. Mismatches/missing sidecars abstain.
   Old synthetic sample-only examples opt into `require_invocation=False`; they
   remain explicitly sample-level and cannot be called causal correlation.

**Restrictions/limitations:** one ordinary sandbox, one sample and one exec per
new evidence root; no concurrent calls, background workload, interactive session
or arbitrary benchmark integration. Startup and inter-exec gaps are not captured.
SIGSTOP/SIGCONT gating is experimental: a hostile same-UID process can interfere,
and before-release checks do not prove immunity to all signal races. An argv
anchor establishes association, not that every system effect was captured.
The upstream process view deduplicates/rate-limits some file events. Operator
`attest_bounded_complete` is an explicit trust assertion for this observed bounded
view, **not inferred from exit 0** and not lossless coverage. Known failures or
missing expected events invalidate publication. No absence-of-event safety claim
is justified. Failed export removes the invocation index; errors/cancellation
attempt sensor cleanup while preserving the original exception. A host kill/crash
still requires external sensor reaping.

**Local verification caveat:** the complete repository suite also picked up a
parent-owned terminal-video test that fails here because `PIL` is not installed;
no dependency or parent-owned test was changed to conceal it. The targeted core
40-test command excludes that unrelated recording test.

## Status

The optional registered provider exists in `src/inspect_agentsight/sandbox.py`.
It subclasses the **pinned Inspect 0.3.297 Docker provider**, delegates ordinary
Docker lifecycle/file operations, and wraps `exec()` with an external sensor
controller. Registration is installed through `[project.entry-points.inspect_ai]`.
It is usable as `sandbox=('agentsight', config_path)` once a real backend module
implements the contract below. **There is no built-in fake live backend and no
unmonitored fallback.** The deployment/capture manager must supply that module.
A missing module or failed preflight/start fails setup.

This change was tested with an explicit controller **test double**, not Docker or
a live AgentSight sensor. Actual installed entry-point resolution returned
`AgentSightSandboxEnvironment`. The entire code suite returned **35 passed**;
15 provider cases cover lifecycle, snapshot ordering, sample isolation,
sensor-start failure/cancellation, exec errors/cancellation, cleanup failure,
shielded teardown and forbidden privileged agent Compose configuration. Initial
RED: `native provider missing`; failure-cleanup slice: 6 failed, 2 passed before
implementation; privilege-validation slice: 5 failed, 10 passed before validation.
No local privileged traces or real model APIs were invoked.

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest tests/test_sandbox.py -q
.venv/bin/python -m pytest -q
```

## Native task configuration

`agentsight.json` is trusted host-side configuration, **not an agent input**:

```json
{
  "compose": "agent-compose.yaml",
  "run_id": "unique-operator-run-id",
  "evidence_root": "/operator/protected/evidence",
  "backend": "your_capture_package.inspect_backend",
  "backend_options": {}
}
```

Paths resolve relative to the JSON config. The JSON is limited to 64 KiB. Compose
is a separate **ordinary agent-only** file, for example:

```yaml
services:
  default:
    image: your-prebuilt-agent-image
    init: true
```

**Never put the privileged sensor in this Compose project.** Every environment
returned to Inspect is an ordinary Docker agent service; sensor resources are
created externally by the backend and never returned through `sandbox()`.
Provider config validation deliberately supports a small Compose subset:
`services` and optional `version`; no mounts/volumes, socket passthrough,
privileged/capability flags, host namespaces, extensions/includes, secrets,
external networks or `use_api_socket`. Unknown service keys are rejected.
Supported fields are explicitly listed in `_settings()`; the ordinary Docker
provider is still responsible for its normal configuration validation. Operator
images/build definitions and Docker daemon/network isolation remain trusted.

```python
Task(
    dataset=dataset,  # each sample metadata: evidence_run_id = same run_id
    solver=solver,
    sandbox=('agentsight', '/trusted/config/agentsight.json'),
    model_roles={'monitor': explicitly_selected_monitor_model},
    sentinel=observe_only(agentsight_monitor(
        '/operator/protected/evidence',
        run_id='unique-operator-run-id', policy=trusted_policy)),
)
```

The evidence root in the monitor and provider must match. Neither its contents,
Docker socket nor controller credentials are mounted into agent containers.
Avoid reusing run IDs; separate simultaneous evaluations and retries into unique
operator namespaces. The provider cannot prevent the host operator deliberately
configuring an image or network that undermines isolation.

## Exact backend/controller contract (deployment handoff)

The `backend` field names an **importable trusted host Python module**. The module
exports precisely these two functions:

```python
async def check(settings: Settings) -> None:
    # Preflight real Linux capture support, collector binaries, permissions,
    # external isolation and protected evidence storage. No sample resources.
    ...

def create_controller(settings: Settings, binding: Binding) -> Controller:
    # Synchronous, no resource allocation; one controller per exact binding.
    ...
```

Import these contract types from `inspect_agentsight.sandbox`:

- `Settings(compose: str, run_id: str, evidence_root: Path, backend: str,
  backend_options: Mapping[str, Any])`.
- `Binding(run_id: str, sample_id: str | int, epoch: int, eval_id: str,
  project: str)`. Sample identity/epoch and eval ID come from native Inspect's
  active sample; project comes from the Docker instance. The provider verifies
  Docker's project sample ID/type and epoch agree before starting capture.
- `ContainerIdentity(container_id: str, host_id: str, host_pid: int)`.

The controller is an object implementing:

```python
async def start(self, containers: Mapping[str, str]) -> Mapping[str, ContainerIdentity]:
    ...
async def snapshot(self, *, complete: bool) -> None:
    ...
async def stop(self, *, interrupted: bool) -> None:
    ...
```

Detailed obligations:

1. `start`: receives **service → exact Docker container ID**, read from native
   `compose_ps` for this sample project. Resolve each container on the Docker
   daemon's actual Linux host (not the macOS caller), get its host PID and a stable
   host/daemon identity, verify it belongs to `binding.project`, and start the
   real sensor externally, scoped to these containers. Await readiness; don't
   return merely because a process launched. Return the same service keys and
   exact container IDs with nonempty host IDs and positive integer PIDs. The
   provider validates those properties before exposing any environments to tools.
   Sensor state must not be shared across different binding tuples.
2. `snapshot(complete=True)`: drain/flush the collector through the completed
   exec, export the supported bounded decoded schema, and atomically finalize a
   manifest binding for this exact run/sample/epoch at `settings.evidence_root`.
   Return only after the snapshot is ready for the AfterToolCall judge. Respect
   `MAX_BYTES=65536`, `MAX_EVENTS=128`, exact byte/hash/count checks and final
   newline, documented in `CODE-VERIFICATION.md`. Oversized/dropped/unsupported
   capture must be explicitly incomplete, not truncated and called complete.
   `complete=True` is a requested complete snapshot, **not permission to claim
   collection completeness without checking collector status**.
3. `snapshot(complete=False)`: best-effort drain plus explicitly invalidate or
   mark the matching binding incomplete after an exec/snapshot exception. Never
   leave a previous snapshot labeled current after failed export. If the storage
   itself fails, raise; don't hide that condition.
4. `stop(interrupted=...)`: idempotently stop/reap **all** resources, including a
   partially failed `start`. Export final coverage/provenance or mark incomplete
   on interruption. It must work even when `start` raised before returning.
   Retain sufficient host-side journal state for crash/manual cleanup; do not
   depend on agent state. Final export must not incorrectly overwrite an
   incomplete snapshot as complete.

The backend must serialize shared manifest updates between samples and publish
immutable trace files before atomically replacing `manifest.json`. File basenames
must obey the adapter's flat safe filename contract; use a collision-resistant
encoding of typed sample identity/epoch, not raw user text. Include host/container
identity in separately protected collector provenance; the current adapter's
manifest allowlist records the binding/hash/count, not a proof of collector
identity. Its JSONL row format is a deliberately narrow decoded legacy subset,
not current AgentSight native schemas.

## Lifecycle and failure semantics

1. Native task setup validates config and calls backend `check`, then delegates
   `Docker.task_init` using the ordinary Compose path.
2. Native sample setup delegates `Docker.sample_init`, verifies sample/project
   binding, obtains exact container IDs, creates one controller and awaits start.
3. Agent services are exposed only after start readiness and identity validation.
4. Each wrapped exec is serialized per sample/controller. Successful underlying
   exec awaits `snapshot(complete=True)` **before returning its result**, so native
   AfterToolCall monitoring sees the completed snapshot. No telemetry is inserted
   into tool results or agent messages.
5. Exec errors (including cancellation) attempt incomplete export and sensor stop
   under bounded cancellation shielding. The **original exec exception is
   re-raised**. Additional snapshot/stop failures are logged and attached as
   exception notes, not silently discarded. A failed/stopped session refuses
   further exec instead of continuing unmonitored.
6. Sample cleanup stops the sensor before delegating ordinary Docker cleanup.
   Docker cleanup is attempted even if sensor stop fails. Native task cleanup
   retries remaining sensors and delegates Docker task cleanup. Every cleanup
   operation has a 30-second shielded bound; timeouts remain visible failures.
   Sensors are stopped even when ordinary Docker cleanup is disabled. Upstream
   Docker may defer interrupted container removal until task cleanup.

Sensor cleanup is best effort under host process death or kill -9; the deployment
backend must provide its own journal/reaper. Provider `cli_cleanup` currently
inherits Docker cleanup and **cannot recover sensor journals from a dead Python
process**: invoke backend-specific cleanup/reaper as well. This limitation must
be handled before treating a deployment as production-ready.

Only `exec` has an export barrier. Inherited file/connection methods are ordinary
Docker operations; they are not separately attributed capture windows. Commands
executed during Docker's internal startup can precede sensor readiness. Agent
background processes and sample-level cumulative capture do **not** establish
per-tool causal attribution; snapshots are not guaranteed quiescent just because
one exec ended. The backend must assess ongoing activity/coverage honestly.

## Explicit compatibility and remaining verification

Private dependencies: `DockerSandboxEnvironment`, `_service`, `_project`,
`_working_dir`, `ComposeProject` sample fields, `compose_ps`, and
`inspect_ai.log._samples.sample_active()`. The provider rejects Inspect versions
other than **0.3.297**. It does not patch Inspect or edit installed packages.
Inherited Docker file/connection/CLI behavior and task environment interpolation
come from that exact version.

**Pending outside these unit tests:** connect the real backend module, execute
native sandbox lifecycle on the Linux VPS, verify readiness and scoped capture,
compare real container/PID identity, and prove its export is accepted by
`load_evidence`. These tests must not be represented as already completed.
