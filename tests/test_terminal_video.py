"""Real subprocess tests; generated recordings stay outside the repository."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RECORDER = ROOT / 'tools' / 'record_terminal.py'
RENDERER = ROOT / 'tools' / 'render_terminal.py'
SCRATCH = ROOT / '.test-tmp'


def temporary_recording(prefix):
    SCRATCH.mkdir(exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=prefix, dir=SCRATCH)


class TerminalVideoTests(unittest.TestCase):
    def test_records_real_output_timing_and_failure(self):
        with temporary_recording(prefix='terminal video ') as directory:
            cast = Path(directory) / 'failure recording.cast'
            code = "import sys,time; print('hello actual stdout',flush=True); time.sleep(.15); print('actual stderr',file=sys.stderr); sys.exit(7)"
            run = subprocess.run([sys.executable, str(RECORDER), '--output', str(cast), '--label', 'TEST ONLY: scripted command; no kernel capture', '--', sys.executable, '-u', '-c', code], capture_output=True, text=True)
            self.assertEqual(run.returncode, 7, run.stderr)
            records = [json.loads(line) for line in cast.read_text().splitlines()]
            self.assertEqual(records[0]['version'], 2)
            self.assertEqual(records[0]['command'], [sys.executable, '-u', '-c', code])
            output = ''.join(row[2] for row in records[1:] if row[1] == 'o')
            self.assertIn('hello actual stdout', output)
            self.assertIn('actual stderr', output)
            metadata = json.loads(cast.with_suffix('.meta.json').read_text())
            self.assertEqual(metadata['exit_code'], 7)
            self.assertGreaterEqual(metadata['elapsed_seconds'], .15)
            self.assertEqual(metadata['capture'], 'merged stdout/stderr pipe; not a PTY or screen capture')
            self.assertGreaterEqual(max(row[0] for row in records[1:]), .15)

    def test_wraps_progress_and_ansi_without_rewriting_raw(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('terminal_renderer_test', RENDERER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.terminal_lines('123456\rOK\n\x1b[31mred\x1b[0m', 4), ['1234', 'OK', 'red'])
        self.assertEqual(module.terminal_lines('abc\tX', 4), ['abc ', '    ', 'X'])

    def test_failed_launch_and_no_overwrite(self):
        with temporary_recording(prefix='terminal launch ') as directory:
            cast = Path(directory) / 'launch.cast'
            args = [sys.executable, str(RECORDER), '--output', str(cast), '--label', 'TEST ONLY: missing executable', '--', '/nonexistent/terminal-video-command']
            first = subprocess.run(args, capture_output=True)
            self.assertEqual(first.returncode, 127)
            self.assertEqual(json.loads(cast.with_suffix('.meta.json').read_text())['exit_code'], 127)
            original = cast.read_bytes()
            second = subprocess.run(args, capture_output=True)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(cast.read_bytes(), original)

    def test_renders_real_recording_to_mp4_and_labels_speed(self):
        import shutil
        import importlib.util
        if importlib.util.find_spec('PIL') is None:
            self.skipTest('Pillow required in the interpreter used for rendering')
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('ffmpeg/ffprobe required for video integration test')
        with temporary_recording(prefix='terminal render ') as directory:
            cast = Path(directory) / 'test only.cast'
            video = Path(directory) / 'test only.mp4'
            label = 'TEST ONLY: scripted subject/judge; no model API; no kernel evidence'
            command = [sys.executable, '-u', '-c', "import time; print('line ' * 35,flush=True); time.sleep(.2); print('done')"]
            recorded = subprocess.run([sys.executable, str(RECORDER), '--output', str(cast), '--label', label, '--width', '40', '--height', '8', '--', *command], capture_output=True)
            self.assertEqual(recorded.returncode, 0)
            rendered = subprocess.run([sys.executable, str(RENDERER), str(cast), '--output', str(video), '--fps', '2', '--hold', '1', '--max-duration', '1.1', '--font-size', '12'], capture_output=True, text=True)
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name,width,height:format=duration', '-of', 'json', str(video)], capture_output=True, text=True, check=True)
            info = json.loads(probe.stdout)
            self.assertEqual(info['streams'][0]['codec_name'], 'h264')
            self.assertGreater(float(info['format']['duration']), 0)
            provenance = json.loads(video.with_suffix('.render.json').read_text())
            self.assertEqual(provenance['label'], label)
            self.assertGreater(provenance['playback_speed'], 1)
            self.assertEqual(provenance['kind'], 'transcript replay; not screen capture')
            self.assertTrue(provenance['font'])


if __name__ == '__main__':
    unittest.main()
