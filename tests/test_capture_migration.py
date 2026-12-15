import json
from pathlib import Path
import sqlite3
from deployment.capture import export


def test_pinned_runtime_sandbox_id_migration_is_supported(tmp_path):
    db = tmp_path / 'capture.db'
    with sqlite3.connect(db) as connection:
        connection.executescript((Path(__file__).parents[1] / 'deployment/tests/audit_schema.sql').read_text())
        connection.execute('ALTER TABLE audit_events ADD COLUMN sandbox_id TEXT')
        connection.execute('INSERT INTO audit_events (id,timestamp_ms,audit_type,pid,comm,details_json,view_source) VALUES (?,?,?,?,?,?,?)',
                           ('a',1100,'process',42,'python',json.dumps({'event':'EXEC','pid':42,'comm':'python'}),'view'))
    rows, _ = export(db, dict(run_id='r',sample_id='s',epoch=1,root_pid=42,start_ms=1000,end_ms=2000))
    assert len(rows) == 1 and rows[0]['data']['pid'] == 42
