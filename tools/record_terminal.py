#!/usr/bin/env python3
"""Record an actual command using only the Python standard library (no shell)."""
import argparse
import codecs
import datetime
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--label', required=True, help='Public factual description, including scripted/model/kernel distinctions')
    parser.add_argument('--width', type=int, default=112)
    parser.add_argument('--height', type=int, default=30)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command or args.width < 20 or args.height < 5:
        parser.error('provide a command after --, width >=20, height >=5')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = args.output.with_suffix('.meta.json')
    raw_path = args.output.with_suffix('.stdout.log')
    if any(path.exists() for path in (args.output, metadata_path, raw_path)):
        parser.error('refusing to overwrite an existing recording or sidecar')
    environment = dict(os.environ, TERM='dumb', NO_COLOR='1', PYTHONUNBUFFERED='1', COLUMNS=str(args.width), LINES=str(args.height))
    start = time.monotonic()
    timestamp = time.time()
    metadata = dict(command=command, label=args.label, started_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), capture='merged stdout/stderr pipe; not a PTY or screen capture', width=args.width, height=args.height)
    with args.output.open('x', encoding='utf-8') as cast, raw_path.open('xb') as raw:
        header = dict(version=2, width=args.width, height=args.height, timestamp=int(timestamp), command=command, title=args.label, env={'TERM': 'dumb'}, **{'capture': metadata['capture']})
        cast.write(json.dumps(header) + '\n')

        def event(text):
            cast.write(json.dumps([round(time.monotonic() - start, 6), 'o', text]) + '\n')
            cast.flush()

        event('[recorder] ' + args.label + '\n$ ' + shlex.join(command) + '\n')
        decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=environment)
            while True:
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    break
                raw.write(chunk)
                raw.flush()
                text = decoder.decode(chunk)
                if text:
                    event(text)
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            tail = decoder.decode(b'', final=True)
            if tail:
                event(tail)
            exit_code = process.wait()
            process.stdout.close()
        except OSError as error:
            exit_code = 127
            metadata['launch_error'] = str(error)
            event('\n[recorder] launch error: ' + str(error) + '\n')
        elapsed = time.monotonic() - start
        metadata.update(exit_code=exit_code, elapsed_seconds=elapsed, raw_transcript=raw_path.name)
        event(f'\n[recorder] exit_code={exit_code}; elapsed={elapsed:.3f}s\n')
        metadata_path.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    return exit_code if exit_code >= 0 else 128 - exit_code


if __name__ == '__main__':
    sys.exit(main())
