#!/usr/bin/env python3
"""Render a recorded dumb-terminal transcript to H.264 MP4; not screen capture."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import textwrap

ANSI = re.compile(r'\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]')


def terminal_lines(text, width):
    """Dumb terminal: wrap columns, overwrite CR progress, expand tabs."""
    lines, line, cursor = [], [], 0
    for char in ANSI.sub('', text):
        if char == '\n':
            lines.append(''.join(line))
            line, cursor = [], 0
        elif char == '\r':
            cursor = 0
        elif char == '\b':
            cursor = max(0, cursor - 1)
        elif char == '\t':
            for _ in range(8 - cursor % 8):
                if cursor == width:
                    lines.append(''.join(line))
                    line, cursor = [], 0
                if cursor < len(line):
                    line[cursor] = ' '
                else:
                    line.append(' ')
                cursor += 1
        elif char.isprintable():
            if cursor == width:
                lines.append(''.join(line))
                line, cursor = [], 0
            if cursor < len(line):
                line[cursor] = char
            else:
                line.append(char)
            cursor += 1
    return lines + [''.join(line)]


def discover_font(explicit, size):
    from PIL import ImageFont
    candidates = [explicit] if explicit else [
        '/System/Library/Fonts/Menlo.ttc',
        '/System/Library/Fonts/Monaco.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
        '/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf',
        '/usr/share/fonts/TTF/DejaVuSansMono.ttf',
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return ImageFont.truetype(candidate, size), candidate
    raise SystemExit('No monospace font found; pass --font /path/to/monospace.ttf')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cast', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--font')
    parser.add_argument('--font-size', type=int, default=18)
    parser.add_argument('--fps', type=int, default=6)
    parser.add_argument('--max-duration', type=float, default=90, help='Accelerate all events uniformly to fit; never truncate')
    parser.add_argument('--hold', type=float, default=4, help='Final-frame hold in seconds')
    parser.add_argument('--ffmpeg', default=shutil.which('ffmpeg'))
    args = parser.parse_args()
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        parser.error('Pillow required for rendering; use a Python interpreter with Pillow installed')
    if not args.ffmpeg:
        parser.error('ffmpeg required; install locally or pass --ffmpeg')
    if args.fps < 1 or args.font_size < 8 or args.hold < 0 or args.max_duration <= args.hold:
        parser.error('fps >=1, font-size >=8, 0 <= hold < max-duration required')
    render_path = args.output.with_suffix('.render.json')
    if args.output.exists() or render_path.exists():
        parser.error('refusing to overwrite video or render metadata')
    records = [json.loads(line) for line in args.cast.read_text(encoding='utf-8').splitlines()]
    header, events = records[0], records[1:]
    metadata = json.loads(args.cast.with_suffix('.meta.json').read_text(encoding='utf-8'))
    if header['version'] != 2 or not events or 'exit_code' not in metadata:
        parser.error('requires complete v2 recording with final exit metadata')
    columns, rows = header['width'], header['height']
    font, font_path = discover_font(args.font, args.font_size)
    cell = math.ceil(font.getlength('M'))
    line_height = args.font_size + 6
    label = metadata['label']
    banner = textwrap.wrap('TRANSCRIPT REPLAY - NOT SCREEN CAPTURE', columns) + textwrap.wrap(label, columns)
    top = 24 + line_height * (len(banner) + 1)
    width = math.ceil((columns * cell + 48) / 2) * 2
    # Reserve enough footer space even for narrow recordings / long runtimes.
    footer_rows = 4 + math.ceil(100 / columns)
    height = math.ceil((top + rows * line_height + line_height * footer_rows + 24) / 2) * 2
    source_duration = max(metadata['elapsed_seconds'], events[-1][0])
    speed = max(1.0, source_duration / (args.max_duration - args.hold))
    duration = source_duration / speed + args.hold
    frames = max(1, math.ceil(duration * args.fps))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    command = [str(args.ffmpeg), '-v', 'error', '-n', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}', '-r', str(args.fps), '-i', 'pipe:0', '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(args.output)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    index, text = 0, ''
    try:
        for frame in range(frames):
            source_time = min(source_duration, frame / args.fps * speed)
            # Always include the final event in the final hold / last frame.
            if frame == frames - 1:
                source_time = source_duration
            changed = False
            while index < len(events) and events[index][0] <= source_time:
                if events[index][1] == 'o':
                    text += events[index][2]
                    changed = True
                index += 1
            if changed or frame == 0:
                visible = terminal_lines(text, columns)[-rows:]
            image = Image.new('RGB', (width, height), '#101722')
            draw = ImageDraw.Draw(image)
            for number, line in enumerate(banner):
                draw.text((24, 16 + number * line_height), line, font=font, fill='#7edce2')
            for number, line in enumerate(visible):
                draw.text((24, top + number * line_height), line, font=font, fill='#e7eaf0')
            footer_y = top + rows * line_height + line_height
            status = f"exit={metadata['exit_code']}" if source_time >= source_duration else 'running (recorded)'
            footer = [f'{speed:.2f}x playback | source {source_time:.2f}/{source_duration:.2f}s', f'{status} | merged stdout/stderr; dumb-terminal replay']
            footer_line = 0
            for line in footer:
                for wrapped in textwrap.wrap(line, columns):
                    draw.text((24, footer_y + footer_line * line_height), wrapped, font=font, fill='#b9c5d6')
                    footer_line += 1
            process.stdin.write(image.tobytes())
    except BaseException:
        process.stdin.close()
        process.wait()
        raise
    process.stdin.close()
    if process.wait() != 0:
        raise SystemExit('ffmpeg failed; no successful render metadata written')
    provenance = dict(kind='transcript replay; not screen capture', label=label, playback_speed=speed, source_elapsed_seconds=source_duration, video_seconds=frames / args.fps, exit_code=metadata['exit_code'], font=font_path, fps=args.fps, source_cast=args.cast.name, source_sha256=hashlib.sha256(args.cast.read_bytes()).hexdigest(), renderer='Pillow + ffmpeg H.264; all events retained, terminal scrollback viewport')
    render_path.write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(provenance, indent=2))


if __name__ == '__main__':
    main()
