"""Synthetic SQLite only: no probes, containers, or real capture."""
import importlib.util
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ExportTests(unittest.TestCase):
    def test_pinned_audit_details_export_without_inventing_syscalls(self):
        spec = importlib.util.spec_from_file_location('capture', ROOT / 'capture.py')
        self.assertTrue(spec.origin and Path(spec.origin).exists(), 'exporter is missing')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'capture.db'
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executescript((ROOT / 'tests/audit_schema.sql').read_text())
                conn.execute('INSERT INTO audit_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                             ('audit-test', 1100, 'process', 42, 'python', 'python', 'exec',
                              '/usr/bin/python', 'observed', None,
                              json.dumps({'event': 'EXEC', 'pid': 42, 'comm': 'python',
                                          'filename': '/usr/bin/python', 'args': ['python']}),
                              'view', .75))
            binding = dict(run_id='run', sample_id='sample', epoch=1,
                           root_pid=42, start_ms=1000, end_ms=2000)
            rows, meta = module.export(db, binding)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['data']['event'], 'EXEC')
            self.assertNotIn('syscall', rows[0]['data'])
            self.assertEqual(rows[0]['timestamp'], 1.1)
            self.assertEqual(meta['binding'], binding)
            self.assertEqual(meta['provenance'], 'agentsight-sqlite-process-view')

    def test_rejects_unbound_empty_native_malformed_or_oversize_evidence(self):
        spec = importlib.util.spec_from_file_location('capture', ROOT / 'capture.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        binding = dict(run_id='r', sample_id='s', epoch=1, root_pid=42,
                       start_ms=1000, end_ms=2000)
        cases = ['missing', 'schema', 'empty', 'binding', 'native', 'pid',
                 'time', 'json', 'event', 'limit']
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                db = Path(tmp) / 'capture.db'
                b = dict(binding)
                if case != 'missing':
                    with closing(sqlite3.connect(db)) as conn, conn:
                        if case != 'schema':
                            conn.executescript((ROOT / 'tests/audit_schema.sql').read_text())
                            if case != 'empty':
                                detail = dict(event='EXEC', pid=42, comm='python')
                                if case == 'event': detail['event'] = 'FAKE'
                                if case == 'pid': detail['pid'] = 999
                                conn.execute('INSERT INTO audit_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                             ('a', 999 if case == 'time' else 1100,
                                              'process', 42, 'python', None, 'exec', None,
                                              'observed', None,
                                              '{' if case == 'json' else json.dumps(detail),
                                              'agent_native' if case == 'native' else 'view', .75))
                if case == 'binding': b['sample_id'] = ''
                with self.assertRaises((ValueError, sqlite3.Error)):
                    module.export(db, b, max_rows=0 if case == 'limit' else 100)
                if case == 'missing': self.assertFalse(db.exists())

    def test_child_ancestry_does_not_depend_on_equal_millisecond_id_order(self):
        spec = importlib.util.spec_from_file_location('capture', ROOT / 'capture.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'capture.db'
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executescript((ROOT / 'tests/audit_schema.sql').read_text())
                for id_, data in [('a', dict(event='FILE_OPEN', pid=43, comm='python', filepath='/tmp/public')),
                                  ('z', dict(event='EXEC', pid=43, ppid=42, comm='python'))]:
                    conn.execute('INSERT INTO audit_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                 (id_, 1100, 'file' if id_ == 'a' else 'process', 43, 'python',
                                  None, 'write' if id_ == 'a' else 'exec', None, 'observed', None,
                                  json.dumps(data), 'view', .75))
            rows, _ = module.export(db, dict(run_id='r', sample_id='s', epoch=1,
                                             root_pid=42, start_ms=1000, end_ms=2000))
            self.assertEqual(len(rows), 2)

    def test_explicit_finalization_preserves_native_event_names_and_core_contract(self):
        spec = importlib.util.spec_from_file_location('capture', ROOT / 'capture.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(hasattr(module, 'finalize'), 'finalizer missing')
        rows = [dict(source='process', timestamp=1.1,
                     data=dict(event='EXEC', pid=42, comm='python',
                               filename='/usr/bin/python', full_command='python demo.py'))]
        binding = dict(run_id='r', sample_id=7, epoch=1, root_pid=42, start_ms=1000, end_ms=2000)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'final'
            with self.assertRaises(ValueError):
                module.finalize(out, rows, binding, synthetic=True, attest_complete=False)
            self.assertFalse(out.exists())
            module.finalize(out, rows, binding, synthetic=True, attest_complete=True)
            manifest = json.loads((out / 'manifest.json').read_text())
            entry = manifest['bindings'][0]
            self.assertEqual(entry['sample_id'], 7)
            self.assertTrue(entry['synthetic'])
            payload = (out / entry['file']).read_bytes()
            event = json.loads(payload)
            self.assertEqual(set(event['data']), {'comm', 'pid', 'syscall', 'args'})
            self.assertEqual(event['data']['syscall'], 'EXEC')  # event label, NOT inferred execve
            self.assertEqual(event['data']['args'], ['/usr/bin/python', 'python demo.py'])
            import hashlib
            self.assertEqual(entry['sha256'], hashlib.sha256(payload).hexdigest())
            self.assertEqual(entry['bytes'], len(payload))
            try:
                from inspect_agentsight import load_evidence
            except ImportError:
                pass  # stdlib-only deployment suite does not install core dependencies
            else:
                evidence = load_evidence(out, 'r', 7, 1)
                self.assertEqual(evidence.status, 'available')
            with self.assertRaises(ValueError):
                module.finalize(Path(tmp) / 'too-large', rows * 129, binding,
                                synthetic=True, attest_complete=True)


class LifecycleTests(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location('orchestrate', ROOT / 'orchestrate.py')
        self.assertTrue(Path(spec.origin).exists(), 'orchestrator is missing')
        import sys
        sys.path.insert(0, str(ROOT))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_requires_linux_and_explicit_opt_in_before_any_docker_call(self):
        module = self.load()
        for host, opt in [('Darwin', True), ('Linux', False)]:
            with self.subTest(host=host), self.assertRaises(ValueError):
                module.guard(host, opt)

    def test_graceful_stop_is_verified_before_export(self):
        module = self.load()
        calls = []
        def execute(args):
            calls.append(args)
            if args[:2] == ['docker', 'inspect']:
                return '[{"State":{"Running":false,"ExitCode":0,"OOMKilled":false}}]'
            return ''
        module.stop_sensor(['docker', 'compose'], 'id', execute)
        self.assertEqual(calls[0], ['docker', 'compose', 'stop', '-t', '30', 'sensor'])
        self.assertEqual(calls[1], ['docker', 'inspect', 'id'])
        def killed(args):
            return '[{"State":{"Running":false,"ExitCode":137,"OOMKilled":false}}]'
        with self.assertRaises(ValueError):
            module.stop_sensor(['docker', 'compose'], 'id', killed)

    def test_capture_lifecycle_writes_bridge_only_after_graceful_stop(self):
        module = self.load()
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'new'
            calls = []
            def execute(args):
                calls.append(args)
                if 'ps' in args: return 'sensor-id' if args[-1] == 'sensor' else 'sandbox-id'
                if args[:2] == ['docker', 'inspect']:
                    if args[-1] == 'sandbox-id':
                        return '[{"State":{"Running":true,"Pid":42}}]'
                    return '[{"State":{"Running":false,"ExitCode":0,"OOMKilled":false}}]'
                if 'exec' in args:
                    with closing(sqlite3.connect(out / 'capture.db')) as conn, conn:
                        conn.executescript((ROOT / 'tests/audit_schema.sql').read_text())
                        conn.execute('INSERT INTO audit_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                     ('a', 1500, 'process', 42, 'python', None, 'exec', None,
                                      'observed', None, '{"event":"EXEC","pid":42}', 'view', .75))
                return ''
            with patch.object(module.platform, 'system', return_value='Linux'), \
                    patch.object(module.time, 'time', side_effect=[1, 2]):
                module.capture(out, 'r', 's', 1, True, execute, lambda _: None)
            self.assertTrue((out / 'events.jsonl').is_file())
            self.assertEqual(json.loads((out / 'metadata.json').read_text())['binding']['root_pid'], 42)
            self.assertIn('stop', calls[-4])
            self.assertIn('inspect', calls[-3])
            self.assertIn('logs', calls[-2])
            self.assertIn('down', calls[-1])
            self.assertTrue((out / 'sensor.log').is_file())

    def test_failed_sensor_preserves_logs_but_publishes_no_metadata(self):
        module = self.load()
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'new'
            calls = []
            def execute(args):
                calls.append(args)
                if 'ps' in args: return 'sensor-id' if args[-1] == 'sensor' else 'sandbox-id'
                if args[:2] == ['docker', 'inspect']:
                    if args[-1] == 'sandbox-id':
                        return '[{"State":{"Running":true,"Pid":42}}]'
                    return '[{"State":{"Running":false,"ExitCode":137,"OOMKilled":true}}]'
                if 'logs' in args: return 'Failed to load BPF skeleton'
                return ''
            with patch.object(module.platform, 'system', return_value='Linux'), self.assertRaises(ValueError):
                module.capture(out, 'r', 's', 1, True, execute, lambda _: None)
            self.assertFalse((out / 'metadata.json').exists())
            self.assertIn('Failed to load', (out / 'sensor.log').read_text())
            self.assertIn('down', calls[-1])


class WorkloadTests(unittest.TestCase):
    def test_fixed_public_demo_writes_only_requested_test_directory(self):
        spec = importlib.util.spec_from_file_location('workload', ROOT / 'workload.py')
        self.assertTrue(Path(spec.origin).exists(), 'workload is missing')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            module.perform_demo(Path(tmp))
            self.assertEqual((Path(tmp) / 'agentsight-public-demo.txt').read_text(), 'public demo\\n')


if __name__ == '__main__':
    unittest.main()
