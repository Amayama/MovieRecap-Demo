from pathlib import Path

from utils.ffmpeg_utils import probe, run_ffmpeg


def get_video_info(video_path, target_ratio):
    info = probe(video_path)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = video["avg_frame_rate"].split("/")
    duration = float(info["format"]["duration"])
    return {
        "duration": duration,
        "width": video["width"],
        "height": video["height"],
        "fps": round(int(num) / int(den), 3),
        "target_ratio": target_ratio,
        "target_duration": duration * target_ratio,
    }


def sample_frames(video_path, job_dir, duration, interval=30.0, max_size=768):
    """Save one JPEG every `interval` seconds; timestamps are original-movie seconds."""
    (Path(job_dir) / "frames").mkdir()
    frames = []
    for frame_id in range(int((duration - 1) // interval) + 1):
        timestamp = frame_id * interval
        image_path = f"frames/frame_{frame_id:06d}.jpg"
        run_ffmpeg([
            "-ss", timestamp, "-i", video_path, "-frames:v", 1,
            "-vf", f"scale={max_size}:{max_size}:force_original_aspect_ratio=decrease",
            "-q:v", 3, Path(job_dir) / image_path,
        ])
        frames.append({"frame_id": frame_id, "timestamp": timestamp, "image_path": image_path})
    return frames
