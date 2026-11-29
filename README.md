# MovieRecap-Demo

Movie + subtitles in, narrated English recap video out. Minimal implementation of
`movie_recap_technical_design_v1.1` (Phase 1 + Phase 2: full subtitles and sparse frames
go into one multimodal call).

## Setup

Requires Python 3.10+, `ffmpeg` and `ffprobe` on PATH. Burning subtitles needs an ffmpeg
build with libass (`ffmpeg -filters | grep subtitles`); otherwise set
`output.burn_subtitles: false` in `config.yaml`.

```bash
pip install -r requirements.txt
cp .env.example .env   # OPENAI_API_KEY, OPENAI_BASE_URL, MODEL_NAME (any OpenAI-compatible multimodal model)
```

## Run

```bash
python app.py                           # Gradio UI
python pipeline.py movie.mkv movie.srt  # CLI, prints the job directory
pytest                                  # unit tests (need ffmpeg, no network)
```

Each run writes `outputs/<job_id>/`: `recap.mp4`, `events.json`, `narration.txt`, `recap.srt`,
`metadata.json`, plus intermediates (`video_info.json`, `frames/`, `subtitles.json`,
`raw_response.json`, `audio/`, `segments/`, `generation.log`).

Subtitles and sampled frames are uploaded to the configured model endpoint, and narration text
to the edge-tts online service.

## Layout

| File | Role |
| --- | --- |
| `pipeline.py` | Runs the seven stages in order |
| `modules/video_processor.py` | ffprobe info, frame sampling |
| `modules/subtitle_processor.py` | SRT parsing |
| `modules/recap_generator.py`, `modules/model_client.py`, `modules/schema.py` | Event generation and validation |
| `modules/tts.py`, `modules/budget_controller.py` | Narration audio and duration budget |
| `modules/clip_selector.py` | Final source clips (anchor crop, expansion, slowdown) |
| `modules/video_editor.py`, `modules/subtitle_generator.py` | Segments, recap subtitles, final video |
