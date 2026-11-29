from pydantic import BaseModel, Field


class TimeRange(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class CandidateClip(TimeRange):
    anchor: float
    description: str = Field(min_length=1)
    evidence_frame_ids: list[int] = Field(default_factory=list)


class RecapEvent(BaseModel):
    event_id: int = Field(ge=0)
    title: str = Field(min_length=1)
    narration: str = Field(min_length=1)
    event_span: TimeRange
    candidate_clips: list[CandidateClip] = Field(min_length=1)
    evidence_subtitle_ids: list[int] = Field(default_factory=list)


class RecapPlan(BaseModel):
    language: str
    target_duration: float = Field(gt=0)
    events: list[RecapEvent] = Field(min_length=1)


def validate_plan(plan, movie_duration, frame_ids, subtitle_ids):
    """Cross-field checks. Clamps ends to the movie duration and anchors into
    their clip in place; everything else is returned as an error for the model to fix."""
    errors = []
    prev_start = 0.0
    for position, event in enumerate(plan.events):
        tag = f"event {event.event_id}"
        span = event.event_span
        if event.event_id != position:
            errors.append(f"{tag}: event_id must be {position} (consecutive from 0)")
        span.end = min(span.end, movie_duration)
        if span.start >= span.end:
            errors.append(f"{tag}: event_span must satisfy start < end <= {movie_duration}")
        if bad := sorted(set(event.evidence_subtitle_ids) - subtitle_ids):
            errors.append(f"{tag}: unknown evidence_subtitle_ids {bad}")
        for k, clip in enumerate(event.candidate_clips):
            clip.end = min(clip.end, movie_duration)
            if clip.start >= clip.end:
                errors.append(f"{tag} clip {k}: must satisfy start < end <= {movie_duration}")
                continue
            clip.anchor = min(max(clip.anchor, clip.start), clip.end)
            if clip.start < span.start or clip.end > span.end:
                errors.append(f"{tag} clip {k}: must lie inside event_span")
            if bad := sorted(set(clip.evidence_frame_ids) - frame_ids):
                errors.append(f"{tag} clip {k}: unknown evidence_frame_ids {bad}")
            if clip.start < prev_start:
                errors.append(f"{tag} clip {k}: candidate clips must follow original movie order")
            prev_start = clip.start
    return errors
