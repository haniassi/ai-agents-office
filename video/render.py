"""Render media/my-ai-office.mp4 from video/scene.html.

Requires: pip install playwright && playwright install chromium, and ffmpeg on PATH.
Usage:    python video/render.py
"""
from __future__ import annotations

import base64
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SCENE = (ROOT / "video" / "scene.html").as_uri()
OUT = ROOT / "media" / "my-ai-office.mp4"
FPS = 30
SCENES = [(0, 6.4), (6.4, 12.8), (12.8, 19.2), (19.2, 25.6), (25.6, 32)]  # seconds
ENCODE = ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p"]


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    parts: list[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(SCENE)
        page.wait_for_timeout(500)

        def frame(t: float) -> bytes:
            data = page.evaluate(f"(render({t}), document.getElementById('c').toDataURL('image/jpeg', 0.92))")
            return base64.b64decode(data.split(",", 1)[1])

        for i, (t0, t1) in enumerate(SCENES, 1):
            out = tmp / f"s{i}.mp4"
            ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
                                   "-c:v", "mjpeg", "-i", "-", *ENCODE, str(out)], stdin=subprocess.PIPE)
            for n in range(round((t1 - t0) * FPS)):
                ff.stdin.write(frame(t0 + n / FPS))
            ff.stdin.close()
            if ff.wait() != 0:
                raise SystemExit(f"ffmpeg failed on scene {i}")
            parts.append(out)
            print(f"scene {i}/{len(SCENES)}")
        browser.close()

    listing = tmp / "list.txt"
    listing.write_text("".join(f"file '{p}'\n" for p in parts))
    OUT.parent.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", "-movflags", "+faststart", str(OUT)], check=True)
    print("saved", OUT)


if __name__ == "__main__":
    main()
