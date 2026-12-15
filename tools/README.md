# Truthful terminal transcript video

These tools record **actual command output** and replay it as a terminal-style MP4.
This is **transcript replay, not screen capture**, not a PTY, and not proof by itself
that kernel instrumentation or a model API ran. The persistent video banner must
state the real run's distinction: scripted subject/judge, no model API calls, and
whether real kernel capture was attempted or independently verified. Do not label
synthetic fixtures as kernel capture. No demo recording is bundled with these tools.

## Record on the authorized Linux machine

Recorder prerequisites: Python 3.11+ standard library only. Run from the project
root. Put the benign **project command** after `--`; it is executed directly,
without shell expansion. Do not record SSH commands, key paths, environment dumps,
credentials, private correspondence, or application materials. Review the command
and expected output for secrets **before** recording: output and argv are public
artifacts if published. Environment variables other than TERM are not serialized.

Exact invocation pattern (replace the argv array with the actual project command):

```bash
mkdir -p logs/terminal
# Example argv only: replace with the project's actual live-test CLI.
PROJECT_COMMAND=(python3 path/to/actual_project_cli.py --actual-project-option)
python3 tools/record_terminal.py \
  --output logs/terminal/live.cast --width 112 --height 30 \
  --label 'Scripted subject + judge; no model APIs; AgentSight kernel capture attempted (see logs)' \
  -- "${PROJECT_COMMAND[@]}"
recording_status=$?
printf 'Recorded command status: %s\n' "$recording_status"
```

The placeholder project script above is **not supplied** by this tooling. Use the
actual verified project invocation; do not copy it unchanged. If a calling script
uses `set -e`, explicitly handle failure so you can still retrieve its artifacts.
The recorder returns the child's exit code (signal termination becomes `128+signal`),
including failures. It does not turn a failed run into a successful demo.

Retrieve all three files using your existing secure workflow, **outside** the
recording:

- `live.cast`: asciinema-v2 JSONL, monotonic output-arrival timestamps, argv,
  dimensions, factual label, and clearly marked recorder preamble/final status.
- `live.stdout.log`: exact merged stdout/stderr bytes, without recorder additions.
- `live.meta.json`: UTC start, elapsed seconds, actual exit code, capture method.

Merged pipes preserve the bytes received, not independent stream identity. Child
buffering can delay output; Python children get `PYTHONUNBUFFERED=1`. This is not an
interactive session: stdin is closed, `TERM=dumb`, `NO_COLOR=1`. For non-Python
children, use their own unbuffered-output option when available. Timings are observed
output-arrival timings, not internal execution timestamps. UTF-8 decode replacement
in the cast never changes the raw byte transcript. An interrupted recorder may leave
an incomplete capture; rendering requires the final metadata. Existing targets are
never overwritten. Choose a new basename for every attempt, keeping failed attempts.

## Render locally

Local prerequisites: Python with Pillow, ffmpeg with libx264, and a monospace font.
No global installation is needed on the prepared workstation. Run locally after
retrieving the cast and metadata into `logs/terminal/`:

```bash
python3 tools/render_terminal.py logs/terminal/live.cast \
  --output logs/terminal/live.mp4 --fps 6 --max-duration 90 --hold 4 \
  --ffmpeg /opt/homebrew/bin/ffmpeg
```

Default font discovery checks macOS Menlo/Monaco and Linux DejaVu/Liberation Mono.
Override with `--font '/path with spaces/monospace.ttf' --font-size 18`.
The recorder's width controls wrapping; its height controls the scrolling viewport.
Use roughly 100–112 columns for readable GitHub playback. The renderer handles
plain text, newline, carriage-return progress, backspace, tabs, and strips ANSI
color/control sequences for display. It is not a full terminal emulator; cursor
positioning, alternate screens, wide CJK glyphs and complex interactive TUI output
are unsupported. The original cast/log are untouched.

All recorded events are fed to the replay in order. If the source is longer than
86 seconds, the default 90-second limit uniformly accelerates playback (allowing a
4-second final hold). There are **no silently cut waits**: playback speed and source
elapsed time stay visible, and `.render.json` records the exact speed, source SHA256,
font, exit code and video duration. FPS rounding can add less than one frame to the
limit. At finite FPS, multiple output chunks between frames may appear together;
a short-lived line can scroll out before a video frame. The raw artifacts remain
the complete evidence. No edited output is manufactured. A nonzero exit remains
visible in the final frame and render metadata.

For GitHub, review the clip and raw artifacts first, then separately publish/link
the MP4 using the repository's chosen asset workflow. These scripts never commit,
upload, or change the product README. `logs/` is already ignored: do not accidentally
publish test captures or private output. A video alone is not the complete audit
trail; retain the raw cast, byte log and metadata beside the technical run evidence.

## Verify without any model API or VPS access

```bash
python3 -m unittest discover -s tests -p test_terminal_video.py -v
```

Tests execute tiny local Python commands with actual delays/output, exit 7,
missing-executable failure, paths containing spaces, wrapping/control sequences,
and an actual H.264 encode checked with ffprobe. They label recordings TEST ONLY,
use ignored `.test-tmp/` scratch directories, and remove their artifacts; they do not produce
or claim a live Inspect/AgentSight demo. The video integration test skips if that
interpreter lacks Pillow or ffmpeg/ffprobe; run with the prepared system `python3`
to exercise the encoder, since the project's `.venv` may not contain Pillow.
