import argparse
import json
import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path

import yaml
from dotenv import load_dotenv

from modules.budget_controller import enforce_duration_budget, estimate_word_budget
from modules.clip_selector import select_video_clips, validate_selected_clips
from modules.model_client import ModelClient
from modules.recap_generator import INPUT_MODES, generate_events, resolve_input_mode
from modules.subtitle_generator import generate_recap_subtitles
from modules.subtitle_processor import parse_subtitles
from modules.tts import synthesize_events
from modules.video_editor import compose_recap, render_segments
from modules.video_processor import get_video_info, sample_frames
from utils.ffmpeg_utils import probe_duration

ROOT = Path(__file__).parent
STAGES = [
    "Video Preprocessing",
    "Subtitle Parsing",
    "Narrative Understanding and Event Generation",
    "English Narration Synthesis",
    "Duration Control and Clip Selection",
    "Video Editing",
    "Subtitle Generation and Video Composition",
]
log = logging.getLogger("recap")


def load_config():
    load_dotenv(ROOT / ".env")
    return yaml.safe_load(os.path.expandvars((ROOT / "config.yaml").read_text()))


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False))


def generate_recap(movie_path, subtitle_path=None, config=None, client=None, progress=lambda index, name: None):
    """Run the whole pipeline; returns the job directory holding recap.mp4 and all intermediates."""
    config = config if config is not None else load_config()
    input_mode = resolve_input_mode(config["recap"])
    use_frames = input_mode in ("frames", "frames_and_subtitles")
    use_subtitles = input_mode in ("subtitles", "frames_and_subtitles")

    if not movie_path or not Path(movie_path).is_file():
        raise ValueError(f"Movie file is required and must exist: {movie_path!r}")
    if use_subtitles and (not subtitle_path or not Path(subtitle_path).is_file()):
        raise ValueError(f"Subtitle file is required for input_mode={input_mode!r}")

    out_root = ROOT / config["output"]["directory"]
    base_name = f"{time.strftime('%Y%m%d_%H%M%S')}_{input_mode}"
    job_dir = (out_root / base_name).resolve()
    suffix = 1
    while job_dir.exists():
        job_dir = (out_root / f"{base_name}_{suffix}").resolve()
        suffix += 1
    job_dir.mkdir(parents=True)

    handler = logging.FileHandler(job_dir / "generation.log")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    client = client or ModelClient(config["model"]["model_name"])
    timings = {}

    @contextmanager
    def stage(index):
        name = STAGES[index - 1]
        progress(index, name)
        log.info("[%d/%d] %s", index, len(STAGES), name)
        started = time.time()
        yield
        timings[name] = round(time.time() - started, 2)

    def save_events():
        write_json(job_dir / "events.json", {
            "language": config["recap"]["language"], "target_duration": budget, "events": events,
        })

    try:
        with stage(1):
            video_info = get_video_info(movie_path, config["recap"]["target_ratio"])
            write_json(job_dir / "video_info.json", video_info)
            duration, budget = video_info["duration"], video_info["target_duration"]
            if use_frames:
                frames = sample_frames(movie_path, job_dir, duration,
                                       config["video"]["sampling_interval"], config["video"]["frame_max_size"])
            else:
                frames = []
                log.info("Skipping frame sampling for input_mode=%s", input_mode)

        with stage(2):
            if use_subtitles:
                subtitles = parse_subtitles(subtitle_path)
            else:
                subtitles = []
                log.info("Skipping subtitle parsing for input_mode=%s", input_mode)
            write_json(job_dir / "subtitles.json", subtitles)

        with stage(3):
            word_budget = estimate_word_budget(budget, config["recap"]["estimated_words_per_minute"],
                                               config["recap"]["word_budget_factor"])
            plan = generate_events(client, frames, subtitles, duration, budget, word_budget,
                                   config["recap"], job_dir, config["model"]["max_retries"])
            events = plan.model_dump()["events"]
            save_events()

        def synthesize(batch):
            synthesize_events(batch, job_dir, config["tts"]["voice"], config["tts"]["rate"])

        with stage(4):
            synthesize(events)

        strict_budget = config["recap"].get("strict_budget", False)

        with stage(5):
            enforce_duration_budget(
                events, budget, client, synthesize,
                config["model"]["max_retries"], strict=strict_budget,
            )
            save_events()
            select_video_clips(events, duration, config["alignment"])
            validate_selected_clips(events, duration)
            save_events()

        with stage(6):
            render_segments(movie_path, events, job_dir, config["video"])
            save_events()

        with stage(7):
            generate_recap_subtitles(events, job_dir / "recap.srt")
            (job_dir / "narration.txt").write_text("\n\n".join(e["narration"] for e in events) + "\n")
            recap_path = compose_recap(events, job_dir, config["video"], config["output"]["burn_subtitles"])
            recap_duration = probe_duration(recap_path)

        within_budget = recap_duration <= budget
        budget_overrun_seconds = round(max(0.0, recap_duration - budget), 2)
        write_json(job_dir / "metadata.json", {
            "model_name": client.model_name,
            "model_calls": client.calls,
            "input_mode": input_mode,
            "subtitle_provided": bool(subtitle_path),
            "voice": config["tts"]["voice"],
            "sampling_interval": config["video"]["sampling_interval"] if use_frames else None,
            "sampled_frames": len(frames),
            "subtitle_entries": len(subtitles),
            "events": len(events),
            "word_budget": word_budget,
            "movie_duration": duration,
            "target_duration": budget,
            "recap_duration": recap_duration,
            "within_budget": within_budget,
            "budget_overrun_seconds": budget_overrun_seconds,
            "strict_budget": strict_budget,
            "compression_ratio": round(recap_duration / duration, 4),
            "stage_seconds": timings,
        })
        log.info("recap.mp4: %.2fs (budget %.2fs)", recap_duration, budget)
        if not within_budget:
            message = f"recap.mp4 is {recap_duration:.2f}s, over the {budget:.2f}s budget ({job_dir})"
            if strict_budget:
                raise RuntimeError(message)
            log.warning("%s; continuing because strict_budget is disabled", message)
        return job_dir
    finally:
        log.removeHandler(handler)
        handler.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Generate a narrated movie recap video.")
    parser.add_argument("movie", help="Path to the input movie file (.mp4, .mkv)")
    parser.add_argument("subtitle_pos", nargs="?", default=None,
                        help="Optional positional path to the subtitle file (.srt)")
    parser.add_argument("-s", "--subtitles", dest="subtitles", default=None,
                        help="Path to the subtitle file (.srt); optional when --input-mode frames")
    parser.add_argument("-m", "--input-mode", choices=INPUT_MODES, default=None,
                        help="Model input mode (default: from config.yaml)")
    args = parser.parse_args(argv)
    if args.subtitle_pos and args.subtitles:
        parser.error("Specify subtitles either positionally or with --subtitles, not both.")
    args.subtitles = args.subtitles or args.subtitle_pos
    return args


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args()
    config = load_config()
    if args.input_mode is not None:
        config["recap"]["input_mode"] = args.input_mode
    print(generate_recap(args.movie, args.subtitles, config))
