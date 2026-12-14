import json

import gradio as gr

from pipeline import STAGES, generate_recap, load_config

VOICES = ["en-US-GuyNeural", "en-US-ChristopherNeural", "en-US-AriaNeural", "en-US-JennyNeural"]
INPUT_MODE_CHOICES = [
    ("电影采样帧 (Frames)", "frames"),
    ("字幕 (Subtitles)", "subtitles"),
    ("采样帧 + 字幕 (Frames + Subtitles)", "frames_and_subtitles"),
]


def mmss(seconds):
    return f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"


def ranges(clips):
    return "; ".join(f"{mmss(c['start'])}–{mmss(c['end'])}" for c in clips)


def on_input_mode_change(input_mode):
    return gr.update(interactive=(input_mode != "subtitles"))


def run(movie, subtitles, input_mode, ratio_percent, voice, interval, progress=gr.Progress()):
    if not movie:
        raise gr.Error("请先上传原始电影文件（.mp4 / .mkv）。")
    if input_mode in ("subtitles", "frames_and_subtitles") and not subtitles:
        raise gr.Error("当前输入模式需要上传字幕文件（.srt），或切换为「电影采样帧」模式。")
    config = load_config()
    config["recap"]["input_mode"] = input_mode
    config["recap"]["target_ratio"] = ratio_percent / 100
    config["tts"]["voice"] = voice
    config["video"]["sampling_interval"] = interval
    job_dir = generate_recap(
        movie, subtitles, config,
        progress=lambda index, name: progress((index - 1) / len(STAGES), desc=f"[{index}/{len(STAGES)}] {name}"),
    )
    events = json.loads((job_dir / "events.json").read_text())["events"]
    rows = [
        [e["event_id"], e["title"], e["narration"], ranges(e["candidate_clips"]),
         ranges(e["selected_clips"]), f"{mmss(e['recap_start'])}–{mmss(e['recap_end'])}"]
        for e in events
    ]
    metadata = json.loads((job_dir / "metadata.json").read_text())
    downloads = [str(job_dir / name) for name in ("events.json", "narration.txt", "recap.srt", "metadata.json")]
    return str(job_dir / "recap.mp4"), rows, metadata, downloads


with gr.Blocks(title="Movie Recap Demo") as demo:
    gr.Markdown("# Movie Recap Demo")
    with gr.Row():
        movie = gr.File(label="Movie Upload", file_types=[".mp4", ".mkv"])
        subtitles = gr.File(label="Subtitle Upload (Optional)", file_types=[".srt"])
    input_mode = gr.Radio(
        choices=INPUT_MODE_CHOICES,
        value="frames_and_subtitles",
        label="Model Input Mode",
    )
    with gr.Row():
        ratio = gr.Slider(1, 20, value=5, step=1, label="Target Ratio (%)")
        voice = gr.Dropdown(VOICES, value=VOICES[0], label="Voice")
        interval = gr.Number(value=30, label="Sampling Interval (s)")
    input_mode.change(on_input_mode_change, [input_mode], [interval])
    button = gr.Button("Generate Recap", variant="primary")
    video = gr.Video(label="Generated Recap")
    table = gr.Dataframe(
        headers=["Event", "Title", "Narration", "Candidate Clips", "Source Clips", "Recap Time"],
        label="Narrative Events", wrap=True,
    )
    stats = gr.JSON(label="Generation Statistics")
    files = gr.File(label="Downloads")
    button.click(run, [movie, subtitles, input_mode, ratio, voice, interval], [video, table, stats, files])

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1).launch()
