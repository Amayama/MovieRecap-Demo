EPS = 1e-3


def anchor_crop(start, end, anchor, duration):
    """Crop `duration` seconds out of [start, end], centred on the anchor where possible."""
    s = min(max(anchor - duration / 2, start), end - duration)
    return s, s + duration


def _allocate(lengths, total):
    """Split `total` evenly; windows shorter than their share pass the rest on to the others."""
    allocation = [0.0] * len(lengths)
    remaining = total
    order = sorted(range(len(lengths)), key=lambda i: lengths[i])
    for position, i in enumerate(order):
        allocation[i] = min(lengths[i], remaining / (len(order) - position))
        remaining -= allocation[i]
    return allocation


def _expand(windows, lo, hi, deficit):
    """Grow windows into the free space around them, never past [lo, hi] or each other."""
    for i, w in enumerate(windows):
        right = (windows[i + 1]["start"] if i + 1 < len(windows) else hi) - w["end"]
        grow = min(deficit, max(right, 0.0))
        w["end"] += grow
        deficit -= grow
        left = w["start"] - (windows[i - 1]["end"] if i else lo)
        grow = min(deficit, max(left, 0.0))
        w["start"] -= grow
        deficit -= grow


def select_event_clips(event, floor, ceiling, config):
    """Choose source clips whose played duration equals the event's audio duration.

    floor:   end of the previous event's last selected clip (nothing earlier may be used)
    ceiling: start of the next event's first candidate clip (expansion stops there)
    """
    audio = event["audio_duration"]
    span = event["event_span"]
    lo = max(span["start"], floor)
    hi = min(span["end"], ceiling)

    # Candidate windows in movie order, non-overlapping, after the floor.
    windows, cursor = [], lo
    for clip in sorted(event["candidate_clips"], key=lambda c: c["start"]):
        start = max(clip["start"], cursor)
        if clip["end"] - start > EPS:
            windows.append({"start": start, "end": clip["end"], "anchor": clip["anchor"],
                            "evidence": bool(clip["evidence_frame_ids"]), "source": clip})
            cursor = clip["end"]
    if not windows:
        if hi - lo <= EPS:
            raise RuntimeError(f"Event {event['event_id']}: no usable footage left inside its event span")
        windows = [{"start": lo, "end": hi, "anchor": (lo + hi) / 2, "evidence": False, "source": None}]
    hi = max(hi, windows[-1]["end"])

    # Avoid flash cuts: keep at most audio / min_clip windows, evidence-backed and longer ones first.
    keep = max(1, int(audio // config["preferred_min_clip_duration"]))
    ranked = sorted(windows, key=lambda w: (w["evidence"], w["end"] - w["start"]), reverse=True)
    event["dropped_clips"] = [w["source"] for w in ranked[keep:]]
    windows = sorted(ranked[:keep], key=lambda w: w["start"])

    available = sum(w["end"] - w["start"] for w in windows)
    if available < audio and config["allow_clip_expansion"]:
        _expand(windows, lo, hi, audio - available)
        available = sum(w["end"] - w["start"] for w in windows)

    speed = 1.0
    if available < audio - EPS:
        speed = available / audio
        if not config["allow_video_slowdown"] or speed < config["min_playback_speed"]:
            raise RuntimeError(
                f"Event {event['event_id']}: only {available:.1f}s of footage for {audio:.1f}s of narration"
            )
        selected = [(w["start"], w["end"]) for w in windows]
    else:
        shares = _allocate([w["end"] - w["start"] for w in windows], audio)
        selected = [anchor_crop(w["start"], w["end"], w["anchor"], d) for w, d in zip(windows, shares)]

    event["selected_clips"] = [
        {"start": round(s, 3), "end": round(e, 3), "playback_speed": round(speed, 4)} for s, e in selected
    ]


def select_video_clips(events, movie_duration, config):
    floor = 0.0
    for i, event in enumerate(events):
        if i + 1 < len(events):
            ceiling = min(c["start"] for c in events[i + 1]["candidate_clips"])
        else:
            ceiling = movie_duration
        select_event_clips(event, floor, ceiling, config)
        floor = event["selected_clips"][-1]["end"]


def validate_selected_clips(events, movie_duration):
    """0 <= s1 < t1 <= s2 < t2 <= ... <= L over all selected clips of all events."""
    previous_end = 0.0
    for event in events:
        for clip in event["selected_clips"]:
            if not previous_end <= clip["start"] < clip["end"] <= movie_duration + EPS:
                raise RuntimeError(f"Event {event['event_id']}: selected clip {clip} breaks movie order")
            previous_end = clip["end"]
