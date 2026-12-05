#!/usr/bin/env python3
"""转写直播、提出连续的选段并导出带字幕的 MP4。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

TIMESTAMP = r'(\d{2,}):(\d{2}):(\d{2})[.,](\d{3})'
CUES = ('我跟你说', '其实', '为什么', '后来', '记得', '所以', '那时候', '有一次')
CLOSERS = ('。', '！', '？', '吧', '了', '谢谢')


def run(command, capture=False):
    return subprocess.run(command, check=True, text=True, capture_output=capture).stdout


def executable(argument, name):
    path = shutil.which(argument)
    if not path:
        raise ValueError(f'找不到 {name}，请安装或指定可执行文件路径。')
    return path


def seconds(stamp):
    if not re.fullmatch(TIMESTAMP, stamp):
        return float(stamp)
    hours, minutes, sec, milliseconds = map(int, re.fullmatch(TIMESTAMP, stamp).groups())
    return hours * 3600 + minutes * 60 + sec + milliseconds / 1000


def fingerprint(path):
    with path.open('rb') as file:
        first = file.read(64 * 1024)
        file.seek(max(0, path.stat().st_size - 64 * 1024))
        last = file.read()
    return f'{path.stat().st_size}:{hashlib.sha256(first + last).hexdigest()}'


def duration(path, ffprobe):
    probe = run([ffprobe, '-v', 'error', '-show_entries', 'format=duration:stream=codec_type',
                 '-of', 'json', str(path)], capture=True)
    info = json.loads(probe)
    types = {stream['codec_type'] for stream in info.get('streams', [])}
    length = float(info['format']['duration'])
    if not {'video', 'audio'} <= types or not math.isfinite(length) or length <= 0:
        raise ValueError('素材应有可读的时长、画面和音轨。')
    return length


def read_srt(path, length):
    content = path.read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    cues = []
    for block in re.split(r'\n\s*\n', content.strip()):
        lines = block.splitlines()
        for index, line in enumerate(lines):
            match = re.match(rf'({TIMESTAMP})\s+-->\s+({TIMESTAMP})', line)
            if not match:
                continue
            start, end = seconds(match.group(1)), min(seconds(match.group(6)), length)
            caption = '\n'.join(lines[index + 1:]).strip()
            if caption and 0 <= start < end:
                cues.append({'start': start, 'end': end, 'text': caption})
            break
    return sorted(cues, key=lambda cue: cue['start'])


def transcribe(source, args, length):
    if args.subtitles:
        return read_srt(args.subtitles, length)
    if not args.model or not args.model.is_file():
        raise ValueError('指定本地 Whisper 模型 --model，或提供原片时间轴的 --subtitles。')
    whisper = executable(args.whisper, 'whisper-cli')
    with tempfile.TemporaryDirectory(prefix='live-clip-asr-') as scratch:
        wav = str(Path(scratch) / 'audio.wav')
        stem = Path(scratch) / 'transcript'
        run([args.ffmpeg, '-v', 'error', '-i', str(source), '-vn', '-ac', '1', '-ar', '16000', wav])
        run([whisper, '-m', str(args.model.resolve()), '-f', wav,
             '-l', args.language, '-t', str(args.threads), '-osrt', '-of', str(stem)])
        return read_srt(stem.with_suffix('.srt'), length)


def candidates(cues, length, target, mode, count):
    minimum = min(length, max(6, target * .55))
    maximum = max(minimum, target * 1.3)
    choices = []
    for index, head in enumerate(cues):
        start = max(0, head['start'] - .18)
        segment = []
        for tail in cues[index:]:
            if mode == 'speech' and segment and tail['start'] - segment[-1]['end'] > 4:
                break
            span = tail['end'] - start
            if span > maximum:
                break
            segment.append(tail)
            if span < minimum:
                continue
            preview = ' '.join(item['text'].replace('\n', ' ') for item in segment)
            score = -abs(target - span) / target
            if mode == 'speech':
                score += .16 * sum(cue in head['text'] for cue in CUES)
                score += .12 * tail['text'].endswith(CLOSERS)
                score += min(len(set(preview)) / max(span, 1), 2) * .06
            choices.append((score, start, min(length, tail['end'] + .25), preview[:150]))
    chosen = []
    for _, start, end, preview in sorted(choices, key=lambda row: (-row[0], row[1])):
        if any(min(end, row['end']) - max(start, row['start']) > .25 * min(end-start, row['end']-row['start'])
               for row in chosen):
            continue
        chosen.append({'id': len(chosen) + 1, 'start': round(start, 3),
                       'end': round(end, 3), 'preview': preview})
        if len(chosen) >= count:
            break
    return chosen


def write_srt(path, cues, start, end):
    def stamp(value):
        ms = round(value * 1000)
        minutes, ms = divmod(ms, 60_000)
        hours, minutes = divmod(minutes, 60)
        sec, ms = divmod(ms, 1000)
        return f'{hours:02}:{minutes:02}:{sec:02},{ms:03}'

    blocks = []
    for cue in cues:
        cue_start, cue_end = max(start, cue['start']), min(end, cue['end'])
        if cue_end - cue_start < .04:
            continue
        blocks.append(f"{len(blocks) + 1}\n{stamp(cue_start-start)} --> {stamp(cue_end-start)}\n{cue['text']}\n")
    path.write_text('\n'.join(blocks), encoding='utf-8')
    return bool(blocks)


def analyze(args, source, length):
    if not 6 <= args.target <= 180 or args.count < 1 or args.threads < 1:
        raise ValueError('目标时长为 6 到 180 秒，候选数和线程数需大于 0。')
    cues = transcribe(source, args, length)
    if not cues:
        raise ValueError('没有识别出可用字幕。可检查音轨，或提供已核对的 SRT。')
    picks = candidates(cues, length, args.target, args.mode, args.count)
    data = {'source': source.name, 'fingerprint': fingerprint(source), 'duration': length,
            'mode': args.mode, 'candidates': picks, 'subtitles': cues}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(picks, ensure_ascii=False, indent=2))
    if not picks:
        print('当前转写没有合适的完整候选，可缩短目标时长或在 render 中指定起止点。')


def render(args, source, length):
    plan = json.loads(args.plan.read_text(encoding='utf-8')) if args.plan else None
    if plan and plan['fingerprint'] != fingerprint(source):
        raise ValueError('这份选段计划对应另一份素材。')
    if args.pick is not None:
        if not plan or args.start is not None or args.end is not None:
            raise ValueError('--pick 需要 --plan，且与 --start/--end 二选一。')
        pick = next((row for row in plan['candidates'] if row['id'] == args.pick), None)
        if not pick:
            raise ValueError('该计划里没有此候选编号。')
        start, end = pick['start'], pick['end']
    else:
        start, end = args.start, args.end
    if start is None or end is None or not 0 <= start < end <= length + .001:
        raise ValueError(f'请指定有效出入点。原片时长 {length:.3f} 秒。')
    cues = read_srt(args.subtitles, length) if args.subtitles else (plan or {}).get('subtitles', [])
    output = args.output.resolve()
    if output.suffix.lower() != '.mp4' or source == output:
        raise ValueError('导出路径需为新的 .mp4 文件。')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.live-clip-', dir=output.parent) as scratch:
        srt = Path(scratch) / 'captions.srt'
        has_subtitles = write_srt(srt, cues, start, end)
        filters = []
        if args.crop:
            if not re.fullmatch(r'[1-9]\d*:[1-9]\d*:\d+:\d+', args.crop):
                raise ValueError('--crop 格式为 宽:高:X:Y。')
            filters.append(f'crop={args.crop}')
        if args.portrait:
            filters.extend(('scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2',
                            'pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x16151b', 'setsar=1'))
        else:
            filters.append('scale=trunc(iw/2)*2:trunc(ih/2)*2')
        if options_burn := (args.burn and has_subtitles):
            font = 'PingFang SC' if os.uname().sysname == 'Darwin' else 'Noto Sans CJK SC'
            filters.append("subtitles=captions.srt:force_style="
                           f"'FontName={font},FontSize=15,Outline=1.6,Shadow=0,MarginV=40'")
        rendered = Path(scratch) / 'clip.mp4'
        command = [args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-ss', str(start),
                   '-i', str(source), '-t', str(end - start), '-map', '0:v:0', '-map', '0:a:0',
                   '-vf', ','.join(filters), '-c:v', 'libx264', '-preset', 'fast', '-crf', '19',
                   '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(rendered)]
        subprocess.run(command, cwd=scratch if options_burn else None, check=True)
        actual = duration(rendered, args.ffprobe)
        if abs(actual - (end - start)) > .35:
            raise ValueError(f'导出时长异常：{actual:.3f} 秒。')
        rendered.replace(output)
        if has_subtitles:
            srt.replace(output.with_suffix('.srt'))
    print(f'{output} · {actual:.2f} 秒 · {"带已校对或待校对字幕" if has_subtitles else "无字幕素材"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    analyze_parser = commands.add_parser('analyze')
    render_parser = commands.add_parser('render')
    for child in (analyze_parser, render_parser):
        child.add_argument('source', type=Path)
        child.add_argument('--output', type=Path, required=True)
        child.add_argument('--subtitles', type=Path)
        child.add_argument('--ffmpeg', default=os.environ.get('FFMPEG', 'ffmpeg'))
        child.add_argument('--ffprobe', default=os.environ.get('FFPROBE', 'ffprobe'))
    analyze_parser.add_argument('--whisper', default=os.getenv('WHISPER_CLI', 'whisper-cli'))
    analyze_parser.add_argument('--model', type=Path)
    analyze_parser.add_argument('--language', default='zh')
    analyze_parser.add_argument('--threads', type=int, default=4)
    analyze_parser.add_argument('--mode', choices=('speech', 'song'), default='speech')
    analyze_parser.add_argument('--target', type=float, default=32)
    analyze_parser.add_argument('--count', type=int, default=4)
    render_parser.add_argument('--plan', type=Path)
    render_parser.add_argument('--pick', type=int)
    render_parser.add_argument('--start', type=seconds)
    render_parser.add_argument('--end', type=seconds)
    render_parser.add_argument('--crop')
    render_parser.add_argument('--portrait', action='store_true')
    render_parser.add_argument('--burn', action='store_true')
    args = parser.parse_args()
    try:
        args.ffprobe = executable(args.ffprobe, 'ffprobe')
        if args.command == 'render' or not args.subtitles:
            args.ffmpeg = executable(args.ffmpeg, 'ffmpeg')
        source = args.source.resolve(strict=True)
        length = duration(source, args.ffprobe)
        (analyze if args.command == 'analyze' else render)(args, source, length)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'切片任务失败：{error}\n')


if __name__ == '__main__':
    main()
