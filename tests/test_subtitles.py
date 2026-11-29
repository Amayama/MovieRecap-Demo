import pysrt

from modules.subtitle_generator import generate_recap_subtitles, split_narration
from modules.subtitle_processor import format_subtitles, parse_subtitles

SRT = """1
00:00:12,000 --> 00:00:15,000
<i>Where are you
going?</i>

2
00:00:16,000 --> 00:00:18,000
I need to find him.
"""


def test_parse_and_format(tmp_path):
    path = tmp_path / "movie.srt"
    path.write_text(SRT)
    subtitles = parse_subtitles(str(path))
    assert subtitles == [
        {"subtitle_id": 1, "start": 12.0, "end": 15.0, "text": "Where are you going?"},
        {"subtitle_id": 2, "start": 16.0, "end": 18.0, "text": "I need to find him."},
    ]
    assert format_subtitles(subtitles).splitlines()[0] == "[Subtitle 1 | 12.0–15.0s] Where are you going?"


NARRATION = ("Five-year-old Jack has never known a world beyond the small room where he lives "
             "with his mother, Joy. To him, the room is everything.")


def test_split_keeps_text_and_line_limits():
    cues = split_narration(NARRATION)
    assert " ".join(" ".join(cues).split()) == NARRATION
    for cue in cues:
        lines = cue.split("\n")
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)


def test_recap_srt_covers_event_timeline(tmp_path):
    events = [
        {"narration": NARRATION, "recap_start": 0.0, "audio_duration": 12.0},
        {"narration": "Joy tells Jack the truth.", "recap_start": 12.0, "audio_duration": 3.0},
    ]
    generate_recap_subtitles(events, tmp_path / "recap.srt")
    subs = pysrt.open(str(tmp_path / "recap.srt"))
    assert subs[0].start.ordinal == 0
    assert subs[-1].start.ordinal == 12000 and subs[-1].end.ordinal == 15000
    assert all(a.end <= b.start for a, b in zip(subs, subs[1:]))
