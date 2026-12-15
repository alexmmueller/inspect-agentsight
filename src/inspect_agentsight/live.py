"""Experimental one-exec Linux backend. No container-PID1 capture fallback.

Uses the local Docker Engine socket on an explicitly opted-in dedicated VM.
Source-pinned AgentSight image must already exist. See SANDBOX-INTEGRATION.md.
"""
from dataclasses import asdict
import fcntl
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import secrets
import signal
import socket
import time

import anyio

from .sandbox import ContainerIdentity

SHA = '23cb283e46260e5aef9f8dc1d197f4b23d8ca2ed'
SCRIPT = 'kill -STOP "$$"; exec "$@"'


def current_tool_binding():
    # Inspect 0.3.297 logs its native ToolEvent before invoking the tool, then
    # sets completed afterwards. Restrict to exactly ONE unfinished execution.
    from inspect_ai.log._transcript import transcript
    events = [e for e in transcript().events if e.event == 'tool' and e.completed is None]
    if len(events) != 1 or not events[0].execution_id:
        raise RuntimeError('exactly one native active tool execution required')
    return events[0].id, events[0].execution_id


def validate_exec(detail, container, expected):
    config = detail.get('ProcessConfig', {})
    actual = [config.get('entrypoint'), *config.get('arguments', [])]
    if (detail.get('ContainerID') != container or actual != expected or
            detail.get('Running') is not True or type(detail.get('Pid')) is not int or detail['Pid'] <= 1):
        raise RuntimeError('Docker exec anchor mismatch/ambiguity')
    return detail['Pid']


def clock_anchors(log):
    anchors = {}
    for line in log.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        data = row.get('data', {})
        if row.get('source') == 'diagnostic' and data.get('event') == 'CLOCK_SYNC':
            anchors[data['phase']] = data
    return anchors


def sensor_health(log):
    """Never interpret captured filenames/text as collector health messages."""
    issues, notices = [], []
    optional_btf = any(line.startswith('[') and
                       'libbpf: Error loading .BTF into kernel: -EINVAL. BTF is optional, ignoring.' in line
                       for line in log.splitlines())
    in_btf_dump = False
    for line in log.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict):
            if row.get('source') == 'diagnostic':
                data = row.get('data', {})
                if data.get('level', '').lower() in ('warn', 'warning', 'error'):
                    issues.append(line)
                for key in ('lost_samples', 'dropped', 'dropped_events', 'overflow', 'rate_limit'):
                    value = data.get(key, 0)
                    if value != 0:
                        issues.append(f'{key}={value!r}')
            continue
        if optional_btf and '-- BEGIN BTF LOAD LOG' in line:
            in_btf_dump = True
            continue
        if in_btf_dump:
            if '-- END BTF LOAD LOG' in line:
                in_btf_dump = False
            continue
        if optional_btf and ('libbpf: BTF loading error: -EINVAL' in line or
                             'BTF is optional, ignoring.' in line):
            if not notices:
                notices.append('optional BTF metadata rejected; libbpf explicitly continued')
            continue
        if re.search(r'\b(?:WARN|ERROR)\b', line) or re.search(r'\b(?:lost|dropped|overflow|rate_limit)\b', line, re.I):
            issues.append(line)
    return issues, notices


class _UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')


class Engine:
    async def get(self, path):
        def request():
            connection = _UnixHTTP('localhost', timeout=10)
            try:
                connection.request('GET', path)
                response = connection.getresponse()
                raw = response.read(2 * 1024 * 1024 + 1)
                if response.status != 200 or len(raw) > 2 * 1024 * 1024:
                    raise RuntimeError(f'Docker API failed/bound exceeded: {path} {response.status}')
                return json.loads(raw)
            finally:
                connection.close()
        return await anyio.to_thread.run_sync(request)


async def docker(*args):
    result = await anyio.run_process(['docker', *args], check=False)
    if result.returncode or len(result.stdout) + len(result.stderr) > 2 * 1024 * 1024:
        raise RuntimeError(f'Docker command failed/bound exceeded: {args[:2]}: {result.stderr[:2000]!r}')
    return (result.stdout + result.stderr).decode('utf-8')


def proc_identity(pid):
    text = Path(f'/proc/{pid}/stat').read_text()
    fields = text[text.rfind(')') + 2:].split()
    return fields[0], int(fields[19])  # state and Linux stat field 22/starttime


async def check(settings):
    options = settings.backend_options
    if platform.system() != 'Linux' or options.get('opt_in_isolated_linux_vm') is not True:
        raise RuntimeError('live capture requires explicit isolated Linux VM opt-in')
    if not Path('/sys/kernel/btf/vmlinux').is_file():
        raise RuntimeError('Linux BTF unavailable')
    if options.get('attest_bounded_complete') is not True:
        raise RuntimeError('explicit operator bounded-coverage attestation required; exit 0 is insufficient')
    if not options.get('sensor_image') or not options.get('deployment_dir'):
        raise RuntimeError('sensor_image and deployment_dir required')
    image = json.loads(await docker('image', 'inspect', options['sensor_image']))[0]
    if image.get('Config', {}).get('Labels', {}).get('org.opencontainers.image.revision') != SHA:
        raise RuntimeError('sensor image source revision mismatch')
    await Engine().get('/info')


def create_controller(settings, binding):
    return LiveController(settings, binding)


class LiveController:
    exec_scoped = True

    def __init__(self, settings, binding):
        self.settings, self.binding = settings, binding
        self.engine = Engine()
        self.sensor = None
        self.pid = None
        self.pid_start = None
        self.used = False
        self.lockfile = None
        self.raw_dir = None
        self.record = None

    async def start(self, containers):
        if len(containers) != 1:
            raise RuntimeError('experimental live backend supports one ordinary sandbox only')
        self.service, self.container = next(iter(containers.items()))
        self.settings.evidence_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lockfile = (self.settings.evidence_root / '.live-lock').open('a')
        fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (self.settings.evidence_root / 'invocations.json').exists():
            raise RuntimeError('one sample/exec per NEW evidence root required')
        info = await self.engine.get('/containers/' + self.container + '/json')
        if info['Config']['Labels'].get('com.docker.compose.project') != self.binding.project:
            raise RuntimeError('container project mismatch')
        if not info['State']['Running']:
            raise RuntimeError('container not running')
        self.container = info['Id']
        self.host_id = (await self.engine.get('/info'))['ID']
        # This PID identifies the container ONLY, never the capture root.
        return {self.service: ContainerIdentity(containers[self.service], self.host_id, info['State']['Pid'])}

    async def snapshot(self, *, complete):
        if not complete:
            self.invalidate()
        elif not self.used:
            raise RuntimeError('live evidence requires a daemon-anchored exec')

    def invalidate(self):
        path = self.settings.evidence_root / 'invocations.json'
        if path.exists():
            path.unlink()

    async def _logs(self):
        text = await docker('logs', self.sensor)
        (self.raw_dir / 'sensor.log').write_text(text)
        return text

    async def _anchor(self, baseline, expected):
        with anyio.fail_after(15):
            while True:
                container = await self.engine.get('/containers/' + self.container + '/json')
                new = set(container.get('ExecIDs') or []) - baseline
                candidates = []
                for exec_id in new:
                    detail = await self.engine.get('/exec/' + exec_id + '/json')
                    cfg = detail.get('ProcessConfig', {})
                    if [cfg.get('entrypoint'), *cfg.get('arguments', [])] == expected:
                        candidates.append((exec_id, detail))
                if len(candidates) > 1 or len(new) > 1:
                    raise RuntimeError('concurrent Docker exec ambiguity')
                if candidates:
                    exec_id, detail = candidates[0]
                    if not detail.get('Running') or not detail.get('Pid'):
                        await anyio.sleep(0.05)
                        continue
                    pid = validate_exec(detail, self.container, expected)
                    state, started = proc_identity(pid)
                    if state == 'T':
                        if self.container not in Path(f'/proc/{pid}/cgroup').read_text():
                            raise RuntimeError('exec process cgroup/container mismatch')
                        return exec_id, pid, started
                await anyio.sleep(0.05)

    async def _start_sensor(self):
        options = self.settings.backend_options
        self.sensor = 'ags-' + self.record['invocation_id']
        await docker('run', '-d', '--name', self.sensor, '--privileged', '--pid=host',
                     '--network=none', '--stop-signal=SIGINT', '--memory=1g', '--pids-limit=128',
                     '--mount', 'type=bind,src=/sys,dst=/sys,readonly',
                     '--mount', 'type=bind,src=/usr,dst=/usr,readonly',
                     '--mount', 'type=bind,src=/lib,dst=/lib,readonly',
                     '--mount', f'type=bind,src={self.raw_dir},dst=/evidence',
                     '--entrypoint', '/app/agentsight', options['sensor_image'],
                     'debug', 'trace', '--ssl', 'false', '--ssl-http', 'false',
                     '--process', 'true', '--pid', str(self.pid), '--db', '/evidence/capture.db')
        with anyio.fail_after(20):
            while True:
                state = (await self.engine.get('/containers/' + self.sensor + '/json'))['State']
                if not state['Running']:
                    raise RuntimeError('sensor exited before post-attach readiness')
                log = await self._logs()
                anchors = clock_anchors(log)
                if 'start' in anchors:
                    self.record['ready_clock_sync'] = anchors['start']
                    return
                await anyio.sleep(0.1)

    async def execute(self, run, cmd, *, tool_call_id, execution_id, options):
        if self.used or not tool_call_id or not execution_id:
            raise RuntimeError('one native tool/exec per sample supported; missing/repeated invocation')
        if options.get('timeout') is not None:
            raise RuntimeError('first live PoC requires timeout=None; use the bounded host watchdog')
        self.used = True
        invocation = secrets.token_hex(16)
        expected = ['/bin/sh', '-c', SCRIPT, 'ags-' + invocation, *cmd]
        baseline = set((await self.engine.get('/containers/' + self.container + '/json')).get('ExecIDs') or [])
        self.raw_dir = self.settings.evidence_root / ('raw-' + invocation)
        self.raw_dir.mkdir(mode=0o700)
        self.record = {**asdict(self.binding), 'tool_call_id': tool_call_id,
                       'execution_id': execution_id, 'invocation_id': invocation,
                       'container_id': self.container, 'host_id': self.host_id,
                       'ambiguity': [], 'scope': 'anchored_exec', 'coverage': 'operator-attested bounded process view',
                       'capture_gaps': 'outside this single exec is not captured',
                       'start_ms': int(time.time() * 1000)}
        result = []
        errors = []
        async def running():
            try:
                result.append(await run(expected, **{**options, 'timeout_retry': False}))
            except BaseException as error:
                errors.append(error)
        primary = None
        try:
            with anyio.fail_after(60):
                async with anyio.create_task_group() as group:
                    group.start_soon(running)
                    exec_id, self.pid, self.pid_start = await self._anchor(baseline, expected)
                    self.record.update(docker_exec_id=exec_id, host_pid=self.pid, process_start_ticks=self.pid_start)
                    await self._start_sensor()
                    if proc_identity(self.pid) != ('T', self.pid_start):
                        raise RuntimeError('stopped exec anchor changed before release (possible SIGCONT tampering)')
                    self.record['release_ms'] = int(time.time() * 1000)
                    os.kill(self.pid, signal.SIGCONT)
                if errors:
                    raise errors[0]
                self.record['exec_end_ms'] = int(time.time() * 1000)
                await self._finalize()
                return result[0]
        except BaseException as error:
            primary = error
            self.invalidate()
            raise
        finally:
            try:
                with anyio.fail_after(30, shield=True):
                    await self.stop(interrupted=not bool(result) or not (self.settings.evidence_root / 'invocations.json').exists())
            except BaseException as cleanup_error:
                if primary is None:
                    raise
                primary.add_note(f'live sensor cleanup failure: {cleanup_error!r}')

    async def _finalize(self):
        # cmd_trace stops driving the stream on shutdown: observe root EXIT
        # before stopping, rather than assuming shutdown drains its event stream.
        with anyio.fail_after(10):
            while True:
                log = await self._logs()
                seen_exit = False
                for line in log.splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get('source') == 'process' and row.get('data', {}).get('event') == 'EXIT' and row['data'].get('pid') == self.pid:
                        seen_exit = True
                if seen_exit:
                    break
                await anyio.sleep(0.1)
        await docker('stop', '--signal=SIGINT', '--time=20', self.sensor)
        state = (await self.engine.get('/containers/' + self.sensor + '/json'))['State']
        log = await self._logs()
        if state['Running'] or state['ExitCode'] != 0 or state['OOMKilled']:
            raise RuntimeError('sensor failed graceful shutdown')
        anchors = clock_anchors(log)
        if 'start' not in anchors:
            raise RuntimeError('sensor missing post-attach start clock anchor')
        # End CLOCK_SYNC is not guaranteed to reach stdout: cmd_trace stops
        # consuming its stream on SIGINT. This is not a lossless collection claim.
        # Known loss/failure diagnostics invalidate, independently of exit code.
        health_issues, health_notices = sensor_health(log)
        self.record['sensor_health_notices'] = health_notices
        if health_issues:
            raise RuntimeError('sensor health diagnostic: capture is incomplete')
        self.record.update(end_ms=int(time.time() * 1000), clock_anchors=anchors)
        location = Path(self.settings.backend_options['deployment_dir']) / 'capture.py'
        spec = importlib.util.spec_from_file_location('_agentsight_deployment_capture', location)
        capture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(capture)
        if capture.SHA != SHA:
            raise RuntimeError('deployment exporter source pin mismatch')
        bound = {key: self.record[key] for key in ('run_id','sample_id','epoch','start_ms','end_ms')}
        bound['root_pid'] = self.pid  # actual exec PID, NOT container init
        rows, metadata = capture.export(self.raw_dir / 'capture.db', bound)
        executed = {row['data']['pid'] for row in rows if row['data']['event'] == 'EXEC'}
        exited = {row['data']['pid'] for row in rows if row['data']['event'] == 'EXIT'}
        if self.pid not in executed or executed - exited:
            raise RuntimeError('missing root EXEC/EXIT or surviving/ambiguous descendants')
        self.record['descendant_host_pids'] = metadata['host_pids']
        self.record['native_metadata'] = metadata
        self.record['synthetic'] = False
        snapshot = 'exec-' + self.record['invocation_id']
        capture.finalize(self.settings.evidence_root / snapshot, rows, bound,
                         synthetic=False, attest_complete=True)
        # Preserve source rows separately; legacy mapping does not fabricate syscalls.
        native = ''.join(json.dumps(row) + '\n' for row in rows).encode()
        (self.raw_dir / 'native-events.jsonl').write_bytes(native)
        self.record['native_sha256'] = hashlib.sha256(native).hexdigest()
        self.record['snapshot'] = snapshot
        publish_invocation(self.settings.evidence_root, self.record)

    async def stop(self, *, interrupted):
        primary = None
        if self.pid and self.pid_start:
            try:
                if proc_identity(self.pid)[1] == self.pid_start:
                    os.kill(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except FileNotFoundError:
                pass
        if self.sensor:
            try:
                await docker('rm', '--force', self.sensor)
            except BaseException as error:
                primary = error
            else:
                self.sensor = None
        if interrupted:
            self.invalidate()
        if self.lockfile:
            self.lockfile.close()
            self.lockfile = None
        if primary:
            raise primary


def publish_invocation(root, record):
    payload = json.dumps({'schema':'agentsight-invocation-v1','invocations':[record]}, indent=2).encode()
    if len(payload) > 65536:
        raise RuntimeError('invocation sidecar exceeds bound')
    tmp = root / '.invocations.tmp'
    tmp.write_bytes(payload)
    tmp.chmod(0o400)
    os.replace(tmp, root / 'invocations.json')
