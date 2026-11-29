import copy

import pytest
from pydantic import ValidationError

from modules.budget_controller import estimate_word_budget
from modules.schema import RecapPlan, validate_plan

PLAN = {
    "language": "en-US",
    "target_duration": 360.0,
    "events": [
        {
            "event_id": 0, "title": "Life in Captivity", "narration": "Jack lives in a room.",
            "event_span": {"start": 60.0, "end": 240.0},
            "candidate_clips": [
                {"start": 90.0, "end": 110.0, "anchor": 90.0, "description": "Inside the room.", "evidence_frame_ids": [3]},
                {"start": 180.0, "end": 195.0, "anchor": 180.0, "description": "The room.", "evidence_frame_ids": [6]},
            ],
            "evidence_subtitle_ids": [12, 13],
        },
        {
            "event_id": 1, "title": "The Truth", "narration": "Joy tells Jack the truth.",
            "event_span": {"start": 1680.0, "end": 1920.0},
            "candidate_clips": [
                {"start": 1740.0, "end": 1770.0, "anchor": 1740.0, "description": "Joy talks.", "evidence_frame_ids": [58]},
            ],
            "evidence_subtitle_ids": [],
        },
    ],
}


def check(plan, duration=7200.0):
    return validate_plan(RecapPlan.model_validate(plan), duration, set(range(240)), set(range(1, 500)))


def test_valid_plan():
    assert check(PLAN) == []


def test_missing_narration_rejected():
    plan = copy.deepcopy(PLAN)
    plan["events"][0]["narration"] = ""
    with pytest.raises(ValidationError):
        RecapPlan.model_validate(plan)


def test_cross_field_errors():
    plan = copy.deepcopy(PLAN)
    plan["events"][1]["event_id"] = 5
    plan["events"][0]["candidate_clips"][0]["evidence_frame_ids"] = [999]
    plan["events"][0]["evidence_subtitle_ids"] = [0]
    plan["events"][0]["candidate_clips"][1]["start"] = 250.0  # start >= end
    plan["events"][1]["candidate_clips"][0]["end"] = 2000.0  # outside event_span
    errors = "\n".join(check(plan))
    for expected in ("event_id must be 1", "unknown evidence_frame_ids [999]", "unknown evidence_subtitle_ids [0]",
                     "start < end", "inside event_span"):
        assert expected in errors


def test_out_of_order_clips_rejected():
    plan = copy.deepcopy(PLAN)
    plan["events"][1]["event_span"] = {"start": 10.0, "end": 50.0}
    plan["events"][1]["candidate_clips"][0].update(start=20.0, end=40.0, anchor=30.0)
    assert any("movie order" in e for e in check(plan))


def test_small_overruns_are_clamped():
    plan = RecapPlan.model_validate(PLAN)
    assert validate_plan(plan, 1900.0, set(range(240)), set(range(1, 500))) == []
    assert plan.events[1].event_span.end == 1900.0
    plan.events[0].candidate_clips[0].anchor = 500.0
    validate_plan(plan, 1900.0, set(range(240)), set(range(1, 500)))
    assert plan.events[0].candidate_clips[0].anchor == 110.0


def test_word_budget_matches_design_table():
    assert [estimate_word_budget(b) for b in (180, 270, 360)] == [427, 641, 855]
