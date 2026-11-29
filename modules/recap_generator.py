import json
from pathlib import Path

from pydantic import ValidationError

from modules.model_client import image_part, text_part
from modules.schema import RecapPlan, validate_plan
from modules.subtitle_processor import format_subtitles

PROMPT = (Path(__file__).parent.parent / "prompts" / "recap_generation.txt").read_text()


def generate_events(client, frames, subtitles, movie_duration, target_duration,
                    word_budget, recap_config, job_dir, max_retries=2):
    """One multimodal inference over all subtitles and sampled frames -> validated RecapPlan."""
    system = PROMPT.format(
        movie_duration=round(movie_duration, 1),
        target_duration=round(target_duration, 1),
        word_budget=word_budget,
        min_events=recap_config["preferred_min_events"],
        max_events=recap_config["preferred_max_events"],
    )
    content = [text_part("Complete timestamped subtitles:\n" + format_subtitles(subtitles))]
    if frames:
        content.append(text_part("Chronologically ordered timestamped frames:"))
    for frame in frames:
        content.append(text_part(f"[Frame {frame['frame_id']} | Timestamp: {frame['timestamp']:.1f}s]"))
        content.append(image_part(Path(job_dir) / frame["image_path"]))
    content.append(text_part("Output JSON Schema:\n" + json.dumps(RecapPlan.model_json_schema())))

    frame_ids = {f["frame_id"] for f in frames}
    subtitle_ids = {s["subtitle_id"] for s in subtitles}
    responses, feedback = [], []
    for _ in range(max_retries + 1):
        raw = client.generate(system, content + feedback)
        responses.append(raw)
        (Path(job_dir) / "raw_response.json").write_text(json.dumps(responses, indent=2))
        try:
            plan = RecapPlan.model_validate_json(raw)
            errors = validate_plan(plan, movie_duration, frame_ids, subtitle_ids)
        except ValidationError as e:
            errors = [str(e)]
        if not errors:
            return plan
        feedback = [text_part(
            "Your previous output was invalid:\n" + raw
            + "\n\nValidation errors:\n" + "\n".join(errors)
            + "\n\nReturn a corrected JSON object. Do not reorder the narrative."
        )]
    raise RuntimeError("Event generation failed validation:\n" + "\n".join(errors))
