import pytest

from modules.clip_selector import (anchor_crop, select_event_clips, select_video_clips,
                                   validate_selected_clips)

CONFIG = {"preferred_min_clip_duration": 2.0, "allow_clip_expansion": True,
          "allow_video_slowdown": True, "min_playback_speed": 0.85}


def clip(start, end, anchor=None, frames=(1,)):
    return {"start": start, "end": end, "anchor": start if anchor is None else anchor,
            "description": "x", "evidence_frame_ids": list(frames)}


def event(event_id, audio, span, clips):
    return {"event_id": event_id, "audio_duration": audio,
            "event_span": {"start": span[0], "end": span[1]}, "candidate_clips": clips}


def played(e):
    return sum((c["end"] - c["start"]) / c["playback_speed"] for c in e["selected_clips"])


def test_anchor_crop_design_example():
    assert anchor_crop(120, 150, 137, 10) == (132, 142)
    assert anchor_crop(120, 150, 121, 10) == (120, 130)
    assert anchor_crop(120, 150, 149, 10) == (140, 150)


def test_multi_clip_even_split_with_redistribution():
    e = event(0, 12.0, (0, 300), [clip(90, 110), clip(180, 183), clip(200, 230)])
    select_event_clips(e, 0.0, 7200.0, CONFIG)
    lengths = [c["end"] - c["start"] for c in e["selected_clips"]]
    assert lengths == [4.5, 3.0, 4.5]
    assert e["selected_clips"][0] == {"start": 90.0, "end": 94.5, "playback_speed": 1.0}


def test_short_audio_drops_clips_without_evidence_first():
    e = event(0, 5.0, (0, 300), [clip(10, 30, frames=()), clip(50, 70), clip(90, 110)])
    select_event_clips(e, 0.0, 7200.0, CONFIG)
    assert [c["start"] for c in e["selected_clips"]] == [50.0, 90.0]
    assert [c["start"] for c in e["dropped_clips"]] == [10]


def test_expansion_stays_inside_span_and_before_next_event():
    e = event(0, 16.0, (95, 400), [clip(100, 106)])
    select_event_clips(e, 0.0, 110.0, CONFIG)  # next event's candidates start at 110
    assert e["selected_clips"] == [{"start": 95.0, "end": 110.0, "playback_speed": 0.9375}]
    e = event(0, 12.0, (95, 400), [clip(100, 106)])
    select_event_clips(e, 0.0, 110.0, CONFIG)
    assert e["selected_clips"] == [{"start": 98.0, "end": 110.0, "playback_speed": 1.0}]


def test_slowdown_within_limit_and_failure_beyond():
    e = event(0, 10.0, (100, 109), [clip(100, 109)])
    select_event_clips(e, 0.0, 7200.0, CONFIG)
    assert e["selected_clips"] == [{"start": 100.0, "end": 109.0, "playback_speed": 0.9}]
    assert played(e) == pytest.approx(10.0)
    with pytest.raises(RuntimeError):
        select_event_clips(event(0, 10.0, (100, 105), [clip(100, 105)]), 0.0, 7200.0, CONFIG)


def test_global_order_with_overlapping_candidates():
    events = [
        event(0, 10.0, (100, 200), [clip(120, 150, anchor=145)]),
        event(1, 10.0, (130, 300), [clip(140, 170, anchor=141)]),
        event(2, 8.0, (160, 300), [clip(165, 168), clip(250, 260)]),
    ]
    select_video_clips(events, 300.0, CONFIG)
    validate_selected_clips(events, 300.0)
    assert events[0]["selected_clips"][0] == {"start": 140.0, "end": 150.0, "playback_speed": 1.0}
    assert events[1]["selected_clips"][0]["start"] == 150.0
    for e in events:
        assert played(e) == pytest.approx(e["audio_duration"], abs=0.01)


def test_validate_rejects_overlap():
    events = [{"event_id": 0, "selected_clips": [{"start": 10, "end": 20}]},
              {"event_id": 1, "selected_clips": [{"start": 15, "end": 25}]}]
    with pytest.raises(RuntimeError):
        validate_selected_clips(events, 100.0)
