import asyncio
from pathlib import Path

import edge_tts

from utils.ffmpeg_utils import probe_duration


async def generate_audio(text, output_path, voice="en-US-GuyNeural", rate="+0%"):
    await edge_tts.Communicate(text, voice=voice, rate=rate).save(str(output_path))


def synthesize_events(events, job_dir, voice, rate):
    """One MP3 per event; the measured duration is written back to the event."""
    (Path(job_dir) / "audio").mkdir(exist_ok=True)
    for event in events:
        audio_path = f"audio/event_{event['event_id']:03d}.mp3"
        asyncio.run(generate_audio(event["narration"], Path(job_dir) / audio_path, voice, rate))
        event["audio_path"] = audio_path
        event["audio_duration"] = probe_duration(Path(job_dir) / audio_path)
