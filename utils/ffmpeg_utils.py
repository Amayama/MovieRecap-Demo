import json
import subprocess


def run_ffmpeg(args, cwd=None):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True, cwd=cwd)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


def probe_duration(path):
    return float(probe(path)["format"]["duration"])
