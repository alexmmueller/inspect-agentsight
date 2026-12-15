"""Read-only, bounded bridge for the pinned AgentSight SQLite process view."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3

SHA = '23cb283e46260e5aef9f8dc1d197f4b23d8ca2ed'


COLUMNS = dict(id='TEXT', timestamp_ms='INTEGER', audit_type='TEXT', pid='INTEGER',
               comm='TEXT', subject='TEXT', action='TEXT', target='TEXT', status='TEXT',
               summary='TEXT', details_json='TEXT', view_source='TEXT', confidence='REAL')


def export(db, binding, max_rows=10000):
    if (set(binding) != {'run_id', 'sample_id', 'epoch', 'root_pid', 'start_ms', 'end_ms'}
            or not isinstance(binding['run_id'], str) or not binding['run_id'].strip()
            or type(binding['sample_id']) not in (str, int) or binding['sample_id'] == ''
            or type(binding['epoch']) is not int
            or any(type(binding[k]) is not int for k in ('root_pid', 'start_ms', 'end_ms'))
            or binding['root_pid'] <= 0 or not 0 <= binding['start_ms'] < binding['end_ms']
            or not 1 <= max_rows <= 10000):
        raise ValueError('invalid trusted sample binding or row limit')
    db = Path(db).resolve()
    if not db.is_file() or db.stat().st_size > 64 * 1024 * 1024:
        raise ValueError('missing or oversized capture')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.set_progress_handler(lambda: 1, 2000000)
        conn.row_factory = sqlite3.Row
        schema = {r['name']: r['type'] for r in conn.execute('PRAGMA table_info(audit_events)')}
        # The pinned runtime adds this typed column during its sandbox migration.
        if schema != COLUMNS and schema != {**COLUMNS, 'sandbox_id': 'TEXT'}:
            raise ValueError('pinned audit_events schema mismatch')
        events = conn.execute(
            "SELECT * FROM audit_events WHERE audit_type IN ('process', 'file') "
            'ORDER BY timestamp_ms, id LIMIT ?', (max_rows + 1,)).fetchall()
    if not events or len(events) > max_rows:
        raise ValueError('empty or truncated capture')
    rows, pids, total = [], {binding['root_pid']}, 0
    for event in events:
        detail = event['details_json']
        total += len(detail)
        if len(detail) > 65536 or total > 8 * 1024 * 1024:
            raise ValueError('payload bound exceeded')
        data = json.loads(detail)
        name = data.get('event') if isinstance(data, dict) else None
        if (event['view_source'] != 'view' or not isinstance(name, str)
                or name not in ('EXEC', 'EXIT') and 'FILE_' not in name
                or data.get('pid') != event['pid']
                or not binding['start_ms'] <= event['timestamp_ms'] <= binding['end_ms']):
            raise ValueError('unsupported provenance, event, PID, or capture window')
        rows.append(dict(source='process', timestamp=event['timestamp_ms'] / 1000, data=data))
    # Millisecond ties can sort file rows before their EXEC. Resolve ancestry
    # independently of row IDs, but never accept an unrooted component.
    remaining = {row['data']['pid']: row['data'].get('ppid') for row in rows
                 if row['data']['event'] == 'EXEC'}
    changed = True
    while changed:
        children = {pid for pid, ppid in remaining.items() if ppid in pids} - pids
        pids.update(children)
        changed = bool(children)
    if any(row['data']['pid'] not in pids for row in rows):
        raise ValueError('event outside bound process tree')
    return rows, dict(binding=binding, upstream_sha=SHA,
                      provenance='agentsight-sqlite-process-view', count=len(rows),
                      host_pids=sorted(pids))


def finalize(destination, rows, binding, *, synthetic, attest_complete):
    """Publish only after independent operator coverage review, never from a running DB."""
    import hashlib
    import os
    import tempfile
    if attest_complete is not True or type(synthetic) is not bool or not 1 <= len(rows) <= 128:
        raise ValueError('explicit coverage attestation and 1..128 events required')
    translated = []
    for row in rows:
        data = row['data']
        # Preserve native event labels. EXEC != proof that a particular syscall ran.
        args = [data[k] for k in ('filename', 'full_command', 'filepath') if k in data]
        if (not all(isinstance(a, str) for a in args)
                or not isinstance(data.get('comm'), str) or type(data.get('pid')) is not int):
            raise ValueError('native fields are not representable in legacy subset')
        translated.append(dict(source='process', timestamp=row['timestamp'], data=dict(
            comm=data['comm'], pid=data['pid'], syscall=data['event'], args=args)))
    payload = ''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in translated).encode()
    if len(payload) > 65536:
        raise ValueError('trace exceeds core byte bound')
    entry = {k: binding[k] for k in ('run_id', 'sample_id', 'epoch')}
    entry.update(file='events.jsonl', sha256=hashlib.sha256(payload).hexdigest(),
                 bytes=len(payload), event_count=len(rows), complete=True,
                 synthetic=synthetic, scope='cumulative_sample')
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('destination already exists; snapshots cannot be overwritten')
    with tempfile.TemporaryDirectory(prefix='.snapshot-', dir=destination.parent) as tmp:
        stage = Path(tmp) / 'final'
        stage.mkdir(mode=0o700)
        (stage / 'events.jsonl').write_bytes(payload)
        (stage / 'manifest.json').write_text(json.dumps(dict(
            schema='agentsight-legacy-subset-v1', bindings=[entry]), indent=2) + '\n')
        for path in stage.iterdir():
            path.chmod(0o400)
        os.rename(stage, destination)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Finalize stopped capture after operator coverage review')
    parser.add_argument('--capture-dir', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--attest-complete', action='store_true')
    parser.add_argument('--synthetic', action='store_true')
    options = parser.parse_args()
    metadata = json.loads((options.capture_dir / 'metadata.json').read_text())
    rows, _ = export(options.capture_dir / 'capture.db', metadata['binding'])
    finalize(options.destination, rows, metadata['binding'], synthetic=options.synthetic,
             attest_complete=options.attest_complete)
