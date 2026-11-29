import subprocess

import pytest

from modules.video_editor import compose_recap, render_segments
from utils.ffmpeg_utils import probe, probe_duration

VIDEO = {"output_width": 1280, "output_height": 720, "output_fps": 30, "output_codec": "libx264"}


def lavfi(source, duration, *output):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source, "-t", str(duration),
                    *map(str, output)], check=True)


def test_segments_match_audio_and_concatenate(tmp_path):
    movie = tmp_path / "movie.mp4"
    lavfi("testsrc=size=640x272:rate=24000/1001", 60, "-pix_fmt", "yuv420p", movie)
    (tmp_path / "audio").mkdir()
    events = []
    for event_id, (audio, clips) in enumerate([
        (4.37, [{"start": 5.0, "end": 7.2, "playback_speed": 1.0}, {"start": 10.0, "end": 12.17, "playback_speed": 1.0}]),
        (5.0, [{"start": 20.0, "end": 24.5, "playback_speed": 0.9}]),
    ]):
        path = f"audio/event_{event_id:03d}.mp3"
        lavfi("sine=frequency=440", audio, tmp_path / path)
        events.append({"event_id": event_id, "audio_path": path,
                       "audio_duration": probe_duration(tmp_path / path), "selected_clips": clips})

    render_segments(str(movie), events, tmp_path, VIDEO)
    for e in events:
        streams = {s["codec_type"]: s for s in probe(tmp_path / e["segment_path"])["streams"]}
        assert (streams["video"]["width"], streams["video"]["height"]) == (1280, 720)
        assert e["recap_end"] - e["recap_start"] == pytest.approx(e["audio_duration"], abs=0.1)
    assert events[1]["recap_start"] == events[0]["recap_end"]

    recap = compose_recap(events, tmp_path, VIDEO, burn_subtitles=False)
    assert probe_duration(recap) == pytest.approx(sum(e["audio_duration"] for e in events), abs=0.1)
