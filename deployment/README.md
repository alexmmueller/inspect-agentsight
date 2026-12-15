# Isolated Linux deployment (explicit opt-in)

This directory actually builds upstream AgentSight and places it outside an
unprivileged agent container. **Local verification has not run the image or any
sensor.** Run capture only on a fresh dedicated Linux VM containing public demo
data, never a workstation or a shared Docker host. Docker Engine + Compose v2 and
Python 3 are prerequisites. Nothing here starts a local VM or installs globally.

## Boundary and default

`docker compose -f deployment/compose.yaml up` starts only the harmless sandbox.
The privileged sensor requires the `capture` profile **and** an explicit opt-in
value and a host PID greater than 1. The orchestrator supplies these only after
Linux/opt-in checks. Do not bypass these guards.

The sandbox runs as UID 65534 with all capabilities dropped, no-new-privileges,
read-only root, bounded tmpfs/PIDs/CPU/memory, and no network. Its only mount is
the fixed public workload file; there is no evidence mount, host tree or daemon
socket. The sensor is separate, privileged, host-PID, network-disabled, and mounts
`/sys`, `/usr`, `/lib` read-only plus its private output directory. Neither
container receives a Docker socket; only the trusted host orchestrator uses the
Docker CLI to obtain the exact sandbox host PID. Do not substitute `--comm python`.

**This is same-kernel trust, not independent containment.** A privileged sensor
can compromise the VM; read-only host mounts do not neutralize privilege. Do not
let agent tools execute Docker, arbitrary orchestration commands, or modify
infrastructure. This configuration is an offline fixed workload demo, not an
Inspect agent execution backend or an enforcement mechanism.

## Build and capture — dedicated Linux VM only

From the repository root, as a trusted Docker-capable operator (use root for this
short-lived VM so SQLite ownership remains consistent):

```sh
python3 -m unittest discover -s deployment/tests -v
# Compile only: does not run probes or require privileged build instructions.
docker compose -f deployment/compose.yaml --profile capture build sensor
# Capture requires deliberate opt-in; output must be a NEW directory.
python3 deployment/orchestrate.py --opt-in-linux-vm \
  --output "$PWD/deployment/evidence/run-1" \
  --run-id public-demo --sample-id demo --epoch 1
```

The build checks out exact commit
`23cb283e46260e5aef9f8dc1d197f4b23d8ca2ed`, initializes pinned Git submodules,
and runs upstream `make build` (frontend, visualization, BPF compilation, Rust).
The runtime copies the real `collector/target/release/agentsight` artifact.
Rust 1.92, Node 22, clang/LLVM, libelf/zlib, make, git, cmake/pkg-config are supplied
inside the builder; Rust jobs are limited to one. Base tags and distro/npm
resolution are **not a fully reproducible transitive lock**. Source pinning is
not a claim of bit-for-bit reproducibility. Build/network/resource failures must
be reported, not replaced with fixtures.

The official GHCR multiarch image was resolved to an immutable digest, recorded
in `pins.json`. Its OCI provenance names a **different source revision**, and the
requested commit tag returned 404. Therefore this setup deliberately builds the
requested source instead of silently substituting that published image.

The lifecycle starts the sandbox waiting for a trigger, obtains its host PID,
starts `agentsight debug trace --ssl false --ssl-http false --process true
--pid PID --db /evidence/capture.db --quiet`, waits five seconds, triggers a fixed
public child process/file write, waits five seconds, and sends **SIGINT** via
Compose stop. AgentSight's source handles SIGINT/SIGTERM. Exit 0, not running and
not OOM-killed are required before export. A five-second wait is **not readiness
or coverage proof**. `finally` saves `sensor.log` and tears down the containers;
failed/empty captures never get a trusted manifest. A hard-killed host cannot run
Python cleanup: emergency cleanup is
`docker compose -f deployment/compose.yaml -p inspect-agentsight-demo --profile capture down --timeout 30`.
Only one run of this fixed Compose project may be active at a time.

## Current SQLite → adapter bridge

`capture.py` reads SQLite with `mode=ro`, query-only mode, schema/type checks,
query/row/payload bounds, exact trusted binding, time window and rooted process
ancestry checks. It accepts only the pinned `audit_events` process/file view,
not native agent-session logs. `events.jsonl` and `metadata.json` are intermediate
outputs preserving native details; they are **not** accepted directly by core.

The current native process stream uses `event: EXEC/EXIT/FILE_*`, not a `syscall`
field. Finalization explicitly places the **unchanged event label** in the core
legacy `syscall` slot; it does not invent `execve`, `write`, or syscall arguments.
`args` contains available `filename`, `full_command`, `filepath` strings, in that
order, without shell parsing. This loses other native detail: retain the DB and
metadata outside the agent. A FILE_OPEN observation is not proof of bytes written.

After reviewing the retained log, actual DB events and workload completion for
probe failures, drops, truncation or missing expected events, a trusted operator
may explicitly attest completeness for this *bounded sample snapshot*:

```sh
# DO NOT attest if collector health/coverage is unknown or incomplete.
python3 deployment/capture.py \
  --capture-dir deployment/evidence/run-1 \
  --destination deployment/evidence/final-1 --attest-complete
```

That command re-exports the stopped DB and atomically publishes a new directory
with read-only files, core's exact `agentsight-legacy-subset-v1` manifest, actual
SHA-256/byte/event counts, `scope=cumulative_sample`, and at most 128 events/64KiB.
It refuses overwrite/truncation/empty input. It never automatically infers
`complete=true` merely from exit 0. `--synthetic` is mandatory when finalizing
synthetic test data; never relabel fixtures as a real capture. Operator attestation
is a trust assertion, not a proof of lossless kernel collection. If health cannot
be established, leave the manifest absent so core abstains. Do not expose the
actively written DB or intermediate output to the monitor. The finalized run,
sample-ID type and integer epoch must match independently configured Inspect
metadata (`evidence_run_id`) exactly; this standalone demo does not derive them
from an Inspect evaluation or establish per-tool causation.

## Native Inspect backend handoff (important limitation)

**This implementation exports only after the sensor stops gracefully. It does
not yet expose a reusable `start(target)->handle / snapshot(handle) / stop(handle)`
backend, nor does it provide ongoing per-exec snapshots.** `orchestrate.capture`
runs the complete fixed-demo lifecycle, not an arbitrary Inspect container.
Do not advertise its final whole-sample trace as available at earlier tool calls.
The parent/core integration must own the backend handle, attach to the trusted
container's host PID, stop/verify the sensor before snapshot, and either restart
capture deliberately or document the resulting gaps. Never return the sensor as
an Inspect tool-accessible sandbox.

Reusable Python primitives (import from `deployment/`):

- `orchestrate.stop_sensor(compose_argv, sensor_container_id, execute)` sends SIGINT
  via Compose and verifies Docker state. `execute(argv)` returns stdout text or
  raises on command failure.
- `capture.export(stopped_db, binding)` returns native JSONL-compatible dictionaries
  and metadata. Binding has exactly `run_id`, `sample_id` (string/integer), `epoch`
  (integer), `root_pid`, `start_ms`, `end_ms` (host integers).
- `capture.finalize(new_destination, rows, binding, synthetic=False,
  attest_complete=True)` publishes core's immutable snapshot. The backend must
  establish health/coverage before asserting this; errors must propagate as
  unavailable evidence, never turn into safe observations.

## Source references and verification

All references below use [the pinned source tree](https://github.com/eunomia-bpf/agentsight/tree/23cb283e46260e5aef9f8dc1d197f4b23d8ca2ed):

- `collector/src/cmd_debug.rs:107–198`: actual `debug trace` flags and defaults;
  unlike `record`, it can disable TLS, HTTP, stdio and system capture.
- `collector/src/main.rs:140–151`: graceful Unix signal handling.
- `collector/src/cmd_trace.rs:363–430`: trace lifecycle and shutdown/drop.
- `ext/analysis/src/sinks/sqlite.rs:812–828`: exact audit schema; the SQL table in
  `tests/audit_schema.sql` is copied from that source, not a claimed live DB.
- `ext/analysis/src/view/canonical.rs:202–209,273`: native labels and retained data;
  `view/projection.rs:800–875`: process/file audit rows, `view_source="view"`.
- `bpf/process.c:848–877`: emitted EXEC/EXIT fields; `:625–640`: FILE_OPEN fields.
- `Makefile:3–20`: actual build lifecycle. Source file hashes are in `pins.json`.

Verified locally: nine stdlib deployment tests (synthetic SQLite + mocked Docker
boundary), exact schema checks, unsafe/missing evidence rejection, opt-in guards,
graceful-stop rejection, log retention/cleanup, atomic bounded finalization and
core-loader handoff under the project's installed environment. Compose default
services lists **sandbox only**; capture-profile config and shell syntax validate.
Docker CLI 29.10.0 / Compose 5.7.2 were available, but no Docker daemon was running.
**Unverified locally:** image build, actual CLI executable behavior, Linux BPF
loading/permissions, capture fidelity/completeness and live Inspect integration.
No local VM, probe, private process tracing, TLS capture or real model API was run.
