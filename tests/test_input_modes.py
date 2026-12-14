import json
import subprocess

import gradio as gr
import pytest

import app
import pipeline
from modules.recap_generator import generate_events


class RecordingClient:
    def __init__(self, responses):
        self.model_name = "dummy-model"
        self.responses = list(responses)
        self.calls = 0
        self.requests = []

    def generate(self, system, content):
        self.requests.append((system, content))
        idx = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return self.responses[idx]


def make_plan(frame_ids, subtitle_ids):
    return json.dumps({
        "language": "en-US",
        "target_duration": 3.0,
        "events": [{
            "event_id": 0,
            "title": "Opening",
            "narration": "A short narration.",
            "event_span": {"start": 0.0, "end": 18.0},
            "candidate_clips": [{
                "start": 2.0,
                "end": 12.0,
                "anchor": 6.0,
                "description": "Opening scene.",
                "evidence_frame_ids": frame_ids,
            }],
            "evidence_subtitle_ids": subtitle_ids,
        }],
    })


def make_test_movie(tmp_path):
    movie = tmp_path / "movie.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=24",
         "-t", "20", "-pix_fmt", "yuv420p", str(movie)],
        check=True,
    )
    return movie


def make_test_srt(tmp_path):
    srt = tmp_path / "movie.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:05,000\nHello world.\n")
    return srt


def fake_synthesize(events, job_dir, voice, rate):
    audio_dir = job_dir / "audio"
    audio_dir.mkdir(exist_ok=True)
    for event in events:
        rel = f"audio/event_{event['event_id']:03d}.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440",
             "-t", "2.0", str(job_dir / rel)],
            check=True,
        )
        event["audio_path"] = rel
        event["audio_duration"] = 2.0


def make_config(tmp_path, input_mode):
    config = pipeline.load_config()
    config["recap"]["input_mode"] = input_mode
    config["recap"]["target_ratio"] = 0.2  # 4.0s budget for 20s video
    config["video"]["sampling_interval"] = 10
    config["output"]["directory"] = str(tmp_path / "outputs")
    config["output"]["burn_subtitles"] = False
    return config


def make_sample_frame(tmp_path):
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    img = frames_dir / "frame_000000.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")
    return [{"frame_id": 0, "timestamp": 0.0, "image_path": "frames/frame_000000.jpg"}]


SAMPLE_SUBTITLES = [{"subtitle_id": 1, "start": 1.0, "end": 5.0, "text": "Hello world."}]


def test_generate_events_frames_mode_isolates_subtitles(tmp_path):
    frames = make_sample_frame(tmp_path)
    # Even if subtitles are passed in, frames mode must drop them and reject fabricated subtitle IDs.
    client = RecordingClient([make_plan([0], [1]), make_plan([0], [])])
    recap_cfg = {"input_mode": "frames", "preferred_min_events": 1, "preferred_max_events": 5}

    plan = generate_events(client, frames, SAMPLE_SUBTITLES, 20.0, 3.0, 10, recap_cfg, tmp_path, max_retries=1)

    assert plan.events[0].evidence_subtitle_ids == []
    assert client.calls == 2  # first attempt rejected unknown evidence_subtitle_ids [1]
    system, content = client.requests[0]
    assert "without subtitles" in system
    assert "leave evidence_subtitle_ids as an empty list []" in system
    texts = [part["text"] for part in content if part["type"] == "text"]
    assert any("Chronologically ordered timestamped frames:" in t for t in texts)
    assert not any("Complete timestamped subtitles:" in t for t in texts)
    assert any(part["type"] == "image_url" for part in content)


def test_generate_events_subtitles_mode_isolates_frames(tmp_path):
    frames = make_sample_frame(tmp_path)
    # Even if frames are passed in, subtitles mode must drop them and reject fabricated frame IDs.
    client = RecordingClient([make_plan([0], [1]), make_plan([], [1])])
    recap_cfg = {"input_mode": "subtitles", "preferred_min_events": 1, "preferred_max_events": 5}

    plan = generate_events(client, frames, SAMPLE_SUBTITLES, 20.0, 3.0, 10, recap_cfg, tmp_path, max_retries=1)

    assert plan.events[0].candidate_clips[0].evidence_frame_ids == []
    assert client.calls == 2  # first attempt rejected unknown evidence_frame_ids [0]
    system, content = client.requests[0]
    assert "without visual frames" in system
    assert "leave evidence_frame_ids as an empty list []" in system
    texts = [part["text"] for part in content if part["type"] == "text"]
    assert any("Complete timestamped subtitles:" in t for t in texts)
    assert not any("Chronologically ordered timestamped frames:" in t for t in texts)
    assert not any(part["type"] == "image_url" for part in content)


def test_generate_events_rejects_invalid_or_empty_required_modality(tmp_path):
    recap_cfg = {"input_mode": "invalid", "preferred_min_events": 1, "preferred_max_events": 5}
    with pytest.raises(ValueError, match="Unsupported input_mode"):
        generate_events(RecordingClient([]), [], [], 20.0, 3.0, 10, recap_cfg, tmp_path)

    with pytest.raises(ValueError, match="requires at least one sampled frame"):
        generate_events(
            RecordingClient([]), [], SAMPLE_SUBTITLES, 20.0, 3.0, 10,
            {"input_mode": "frames", "preferred_min_events": 1, "preferred_max_events": 5}, tmp_path,
        )

    with pytest.raises(ValueError, match="requires at least one subtitle entry"):
        generate_events(
            RecordingClient([]), make_sample_frame(tmp_path), [], 20.0, 3.0, 10,
            {"input_mode": "subtitles", "preferred_min_events": 1, "preferred_max_events": 5}, tmp_path,
        )


def test_pipeline_frames_only_without_subtitles(tmp_path, monkeypatch):
    movie = make_test_movie(tmp_path)
    monkeypatch.setattr(pipeline, "synthesize_events", fake_synthesize)
    client = RecordingClient([make_plan([0], [])])

    job_dir = pipeline.generate_recap(str(movie), None, make_config(tmp_path, "frames"), client=client)

    assert job_dir.name.endswith("_frames")
    assert (job_dir / "recap.mp4").exists()
    assert json.loads((job_dir / "subtitles.json").read_text()) == []
    metadata = json.loads((job_dir / "metadata.json").read_text())
    assert metadata["input_mode"] == "frames"
    assert metadata["subtitle_provided"] is False
    assert metadata["sampled_frames"] > 0
    assert metadata["subtitle_entries"] == 0
    assert metadata["sampling_interval"] == 10


def test_pipeline_frames_only_ignores_uploaded_subtitles(tmp_path, monkeypatch):
    movie = make_test_movie(tmp_path)
    srt = make_test_srt(tmp_path)
    monkeypatch.setattr(pipeline, "synthesize_events", fake_synthesize)
    monkeypatch.setattr(
        pipeline, "parse_subtitles",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("parse_subtitles should be skipped")),
    )
    client = RecordingClient([make_plan([0], [])])

    job_dir = pipeline.generate_recap(str(movie), str(srt), make_config(tmp_path, "frames"), client=client)

    metadata = json.loads((job_dir / "metadata.json").read_text())
    assert metadata["input_mode"] == "frames"
    assert metadata["subtitle_provided"] is True
    assert metadata["subtitle_entries"] == 0
    _, content = client.requests[0]
    assert not any("Hello world." in part.get("text", "") for part in content)


def test_pipeline_subtitles_only_skips_frame_sampling_and_cuts_recap(tmp_path, monkeypatch):
    movie = make_test_movie(tmp_path)
    srt = make_test_srt(tmp_path)
    monkeypatch.setattr(pipeline, "synthesize_events", fake_synthesize)
    monkeypatch.setattr(
        pipeline, "sample_frames",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("sample_frames should be skipped")),
    )
    client = RecordingClient([make_plan([], [1])])

    job_dir = pipeline.generate_recap(str(movie), str(srt), make_config(tmp_path, "subtitles"), client=client)

    assert job_dir.name.endswith("_subtitles")
    assert (job_dir / "recap.mp4").exists()
    assert not (job_dir / "frames").exists()
    metadata = json.loads((job_dir / "metadata.json").read_text())
    assert metadata["input_mode"] == "subtitles"
    assert metadata["subtitle_provided"] is True
    assert metadata["sampled_frames"] == 0
    assert metadata["sampling_interval"] is None
    assert metadata["subtitle_entries"] == 1
    _, content = client.requests[0]
    assert not any(part["type"] == "image_url" for part in content)


def test_pipeline_frames_and_subtitles_mode(tmp_path, monkeypatch):
    movie = make_test_movie(tmp_path)
    srt = make_test_srt(tmp_path)
    monkeypatch.setattr(pipeline, "synthesize_events", fake_synthesize)
    client = RecordingClient([make_plan([0], [1])])

    job_dir = pipeline.generate_recap(
        str(movie), str(srt), make_config(tmp_path, "frames_and_subtitles"), client=client,
    )

    assert job_dir.name.endswith("_frames_and_subtitles")
    assert (job_dir / "recap.mp4").exists()
    metadata = json.loads((job_dir / "metadata.json").read_text())
    assert metadata["input_mode"] == "frames_and_subtitles"
    assert metadata["sampled_frames"] > 0
    assert metadata["subtitle_entries"] == 1


def test_pipeline_validates_inputs_before_creating_job_dir(tmp_path):
    movie = make_test_movie(tmp_path)
    out_dir = tmp_path / "outputs"

    with pytest.raises(ValueError, match="Subtitle file is required"):
        pipeline.generate_recap(str(movie), None, make_config(tmp_path, "subtitles"))
    with pytest.raises(ValueError, match="Subtitle file is required"):
        pipeline.generate_recap(str(movie), None, make_config(tmp_path, "frames_and_subtitles"))
    with pytest.raises(ValueError, match="Movie file is required"):
        pipeline.generate_recap(str(tmp_path / "missing.mp4"), None, make_config(tmp_path, "frames"))
    assert not out_dir.exists()


def test_cli_parse_args():
    assert pipeline.parse_args(["movie.mkv"]).subtitles is None
    assert pipeline.parse_args(["movie.mkv"]).input_mode is None

    legacy = pipeline.parse_args(["movie.mkv", "movie.srt"])
    assert legacy.movie == "movie.mkv" and legacy.subtitles == "movie.srt"

    frames = pipeline.parse_args(["movie.mkv", "--input-mode", "frames"])
    assert frames.subtitles is None and frames.input_mode == "frames"

    subs = pipeline.parse_args(["movie.mkv", "-s", "movie.srt", "-m", "subtitles"])
    assert subs.subtitles == "movie.srt" and subs.input_mode == "subtitles"

    with pytest.raises(SystemExit):
        pipeline.parse_args(["movie.mkv", "a.srt", "--subtitles", "b.srt"])


def test_app_input_validation_and_mode_toggle(tmp_path, monkeypatch):
    assert app.on_input_mode_change("subtitles")["interactive"] is False
    assert app.on_input_mode_change("frames")["interactive"] is True
    assert app.on_input_mode_change("frames_and_subtitles")["interactive"] is True

    with pytest.raises(gr.Error, match="电影"):
        app.run(None, None, "frames", 5, app.VOICES[0], 30, progress=lambda *a, **k: None)
    with pytest.raises(gr.Error, match="字幕"):
        app.run("movie.mp4", None, "subtitles", 5, app.VOICES[0], 30, progress=lambda *a, **k: None)
    with pytest.raises(gr.Error, match="字幕"):
        app.run("movie.mp4", None, "frames_and_subtitles", 5, app.VOICES[0], 30, progress=lambda *a, **k: None)

    captured = {}

    def fake_generate(movie, subtitles, config, progress=None):
        captured["movie"] = movie
        captured["subtitles"] = subtitles
        captured["input_mode"] = config["recap"]["input_mode"]
        job_dir = tmp_path / "job"
        job_dir.mkdir()
        (job_dir / "events.json").write_text(json.dumps({"events": []}))
        (job_dir / "metadata.json").write_text(json.dumps({"input_mode": config["recap"]["input_mode"]}))
        return job_dir

    monkeypatch.setattr(app, "generate_recap", fake_generate)
    _, rows, metadata, _ = app.run("movie.mp4", None, "frames", 5, app.VOICES[0], 30, progress=lambda *a, **k: None)
    assert captured == {"movie": "movie.mp4", "subtitles": None, "input_mode": "frames"}
    assert rows == []
    assert metadata == {"input_mode": "frames"}
