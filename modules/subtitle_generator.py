import re
import textwrap

import pysrt


def split_narration(text, line_width=42):
    """Split narration into cues of at most two lines, breaking at sentence ends and word boundaries."""
    cues = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        lines = textwrap.wrap(sentence, line_width, break_long_words=False, break_on_hyphens=False)
        cues += ["\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
    return cues


def generate_recap_subtitles(events, output_path):
    """Write recap.srt on the recap timeline; each event's time is shared out by word count."""
    subs = pysrt.SubRipFile()
    for event in events:
        cues = split_narration(event["narration"])
        total_words = sum(len(c.split()) for c in cues)
        start = event["recap_start"]
        for cue in cues:
            end = start + event["audio_duration"] * len(cue.split()) / total_words
            subs.append(pysrt.SubRipItem(
                index=len(subs) + 1,
                start=pysrt.SubRipTime.from_ordinal(int(start * 1000)),
                end=pysrt.SubRipTime.from_ordinal(int(end * 1000)),
                text=cue,
            ))
            start = end
    subs.save(str(output_path), encoding="utf-8")
