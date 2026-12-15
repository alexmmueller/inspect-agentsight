"""Opt-in isolated Linux VM lifecycle; never accepts arbitrary agent commands."""
import json
import argparse
import os
from pathlib import Path
import platform
import subprocess
import time

from capture import export


def guard(host, opt_in):
    if host != 'Linux' or not opt_in:
        raise ValueError('requires an isolated Linux VM and explicit --opt-in-linux-vm')


def stop_sensor(compose, container, execute):
    execute(compose + ['stop', '-t', '30', 'sensor'])
    state = json.loads(execute(['docker', 'inspect', container]))[0]['State']
    if state['Running'] or state['ExitCode'] != 0 or state['OOMKilled']:
        raise ValueError('sensor did not stop gracefully; evidence is not exportable')


def capture(output, run_id, sample_id, epoch, opt_in, execute=None, wait=time.sleep):
    guard(platform.system(), opt_in)
    if not run_id or type(sample_id) not in (int, str) or type(epoch) is not int:
        raise ValueError('invalid binding')
    output = Path(output).resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    env = dict(os.environ, EVIDENCE_DIR=str(output), AGENTSIGHT_CAPTURE_OPT_IN='isolated-linux-vm')
    if execute is None:
        def execute(args):
            return subprocess.run(args, env=env, check=True, text=True,
                                  stdout=subprocess.PIPE, timeout=120).stdout.strip()
    compose = ['docker', 'compose', '-f', str(Path(__file__).with_name('compose.yaml')),
               '-p', 'inspect-agentsight-demo', '--profile', 'capture']
    binding = dict(run_id=run_id, sample_id=sample_id, epoch=epoch,
                   root_pid=0, start_ms=int(time.time() * 1000), end_ms=0)
    sensor = None
    try:
        execute(compose + ['up', '-d', '--no-deps', 'sandbox'])
        sandbox = execute(compose + ['ps', '-q', 'sandbox'])
        state = json.loads(execute(['docker', 'inspect', sandbox]))[0]['State']
        if not state['Running'] or state['Pid'] <= 1:
            raise ValueError('sandbox not running with a valid host PID')
        binding['root_pid'] = state['Pid']
        env['TARGET_PID'] = str(state['Pid'])
        execute(compose + ['up', '-d', '--no-deps', '--no-build', 'sensor'])
        sensor = execute(compose + ['ps', '-q', 'sensor'])
        # Startup delay is NOT a readiness/coverage claim. Missing evidence fails closed.
        wait(5)
        execute(compose + ['exec', '-T', 'sandbox', 'python', '-c',
                           "from pathlib import Path; Path('/tmp/go').touch()"])
        wait(5)
        stop_sensor(compose, sensor, execute)
        sensor = None
        binding['end_ms'] = int(time.time() * 1000)
        rows, metadata = export(output / 'capture.db', binding)
        (output / 'events.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
        (output / 'metadata.json').write_text(json.dumps(metadata, indent=2) + '\n')
        return metadata
    finally:
        # A failed lifecycle retains the DB but emits no trusted manifest.
        # down also stops a partially started sensor; no process is left tracing.
        try:
            (output / 'sensor.log').write_text(execute(compose + ['logs', '--no-color', 'sensor']))
        finally:
            execute(compose + ['down', '--timeout', '30'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--opt-in-linux-vm', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--sample-id', required=True)
    parser.add_argument('--epoch', required=True, type=int)
    args = parser.parse_args()
    capture(args.output, args.run_id, args.sample_id, args.epoch, args.opt_in_linux_vm)
