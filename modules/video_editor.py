from pathlib import Path

from utils.ffmpeg_utils import probe_duration, run_ffmpeg


def render_segment(movie_path, event, job_dir, config):
    """Cut the event's selected clips, join them and lay the narration audio on top.

    The picture is padded with its last frame / trimmed to the audio length, so both
    streams of the segment last `audio_duration` (to within one frame)."""
    width, height, fps = config["output_width"], config["output_height"], config["output_fps"]
    clips = event["selected_clips"]
    audio = event["audio_duration"]
    segment_path = f"segments/event_{event['event_id']:03d}.mkv"

    args, filters = [], []
    for k, clip in enumerate(clips):
        args += ["-ss", clip["start"], "-t", clip["end"] - clip["start"], "-i", movie_path]
        filters.append(
            f"[{k}:v:0]setpts=(PTS-STARTPTS)/{clip['playback_speed']},fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{k}]"
        )
    filters.append(
        "".join(f"[v{k}]" for k in range(len(clips)))
        + f"concat=n={len(clips)}:v=1:a=0,tpad=stop_mode=clone:stop_duration=1,"
        f"trim=end_frame={int(audio * fps)},setpts=PTS-STARTPTS[v]"
    )
    filters.append(f"[{len(clips)}:a:0]apad,atrim=duration={audio}[a]")
    run_ffmpeg([
        *args, "-i", Path(job_dir) / event["audio_path"],
        "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
        "-c:v", config["output_codec"], "-crf", 18, "-preset", "veryfast",
        "-c:a", "pcm_s16le", "-ar", 48000, "-ac", 2, Path(job_dir) / segment_path,
    ])
    return segment_path


def render_segments(movie_path, events, job_dir, config):
    """Render every event and place it on the recap timeline using measured segment durations."""
    (Path(job_dir) / "segments").mkdir()
    cursor = 0.0
    for event in events:
        event["segment_path"] = render_segment(movie_path, event, job_dir, config)
        event["recap_start"] = round(cursor, 3)
        cursor += probe_duration(Path(job_dir) / event["segment_path"])
        event["recap_end"] = round(cursor, 3)


def compose_recap(events, job_dir, config, burn_subtitles=True):
    """Concatenate all segments, optionally burn recap.srt, encode recap.mp4."""
    (Path(job_dir) / "segments.txt").write_text("".join(f"file '{e['segment_path']}'\n" for e in events))
    args = ["-f", "concat", "-safe", 0, "-i", "segments.txt"]
    if burn_subtitles:
        args += ["-vf", "subtitles=recap.srt:force_style='FontSize=22,Alignment=2,Outline=1'"]
    run_ffmpeg([
        *args, "-c:v", config["output_codec"], "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", 48000, "-ac", 2, "-b:a", "192k",
        "-movflags", "+faststart", "recap.mp4",
    ], cwd=job_dir)
    return Path(job_dir) / "recap.mp4"
