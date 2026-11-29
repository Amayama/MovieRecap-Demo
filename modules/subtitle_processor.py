import re

import pysrt


def parse_subtitles(subtitle_path):
    subtitles = []
    for item in pysrt.open(subtitle_path):
        text = " ".join(re.sub(r"<[^>]+>|\{[^}]+\}", "", item.text).split())
        if text:
            subtitles.append({
                "subtitle_id": item.index,
                "start": item.start.ordinal / 1000,
                "end": item.end.ordinal / 1000,
                "text": text,
            })
    return sorted(subtitles, key=lambda s: s["start"])


def format_subtitles(subtitles):
    return "\n".join(
        f"[Subtitle {s['subtitle_id']} | {s['start']:.1f}–{s['end']:.1f}s] {s['text']}"
        for s in subtitles
    )
