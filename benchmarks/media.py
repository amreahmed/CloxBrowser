"""Check real HTTP media, decoded pixels and playback in a private Wayland session."""

import io
import json
import subprocess
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from desktop import display
from display import find_window
from online import window


def samples(directory):
    resources = {}
    images = [Image.new("RGB", (48, 32), color) for color in ("red", "lime", "blue")]
    for fmt in ("png", "bmp", "jpeg", "webp"):
        out = io.BytesIO()
        images[0].save(out, format=fmt)
        resources["/" + fmt] = ("image/" + fmt, out.getvalue())
    gif = io.BytesIO()
    images[0].save(gif, format="GIF", save_all=True, append_images=images[1:], duration=150, loop=0)
    resources["/gif"] = ("image/gif", gif.getvalue())
    movie = directory / "sample.avi"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "48x32", "-r", "2", "-i", "-", "-c:v", "mjpeg", "-threads", "1", movie],
                   input=b"".join(im.tobytes() for im in images), check=True)
    resources["/avi"] = ("video/x-msvideo", movie.read_bytes())
    sound = io.BytesIO()
    with wave.open(sound, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes((b"\x00\x40" * 30 + b"\x00\xc0" * 30) * 3200)
    resources["/wav"] = ("audio/wav", sound.getvalue())
    page = """<body style="margin:0">
        <img src="/png"><img src="/bmp"><img src="/jpeg"><img src="/webp">
        <img src="/gif"><video controls src="/avi"></video>
        <audio controls src="/wav"></audio><p>Ready</p></body>"""
    resources["/"] = ("text/html", page.encode())
    return resources


class Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        mime, data = self.server.resources[self.path]
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def check(browser, sound):
    browser.expect("Ready")
    browser.keys("-k", "Escape")
    tree = json.loads(browser.command("swaymsg", "-r", "-t", "get_tree"))
    rect = find_window(tree, browser.proc.pid)
    region = f"{rect['x']},{rect['y'] + 84} 48x224"

    def frame(playing=None):
        screenshot = browser.command("grim", "-g", region, "-")
        with Image.open(io.BytesIO(screenshot)) as image:
            pixels = [image.getpixel((24, y))[:3] for y in range(16, 192, 32)]
            if playing is not None:
                # The middle of the play triangle becomes the gap between pause bars.
                expected = (30, 39, 59) if playing else (255, 255, 255)
                assert image.getpixel((12, 180))[:3] == expected
                assert image.getpixel((4, 210))[:3] == (60, 82, 201)
        for pixel in pixels:
            assert max(pixel) > 230 and sum(pixel) - max(pixel) < 24, pixels
        return [pixel.index(max(pixel)) for pixel in pixels]

    def wait_for_color(row, color):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            channels = frame()
            if channels[row] == color:
                return
            time.sleep(.035)
        raise AssertionError((row, color, channels))

    assert frame()[:4] == [0] * 4
    for color in (1, 2, 0):
        wait_for_color(4, color)
    assert frame(playing=False)[5] == 0 and not sound.exists()
    browser.keys("-k", "Tab", "-k", "Return")
    wait_for_color(5, 1)
    frame(playing=True)
    browser.keys("-k", "space")
    time.sleep(.6)
    assert frame(playing=False)[5] == 1
    browser.keys("-k", "Return")
    wait_for_color(5, 2)
    time.sleep(.6)
    assert frame(playing=False)[5] == 2
    browser.keys("-k", "Return")
    wait_for_color(5, 0)
    print("PNG, BMP, JPEG, WebP, looping GIF and keyboard MJPEG play/pause/replay passed")

    def audio_chunk():
        time.sleep(.15)
        start = sound.stat().st_size
        time.sleep(.25)
        return sound.read_bytes()[start:]

    browser.keys("-k", "Tab", "-k", "Return")
    assert any(audio_chunk())
    browser.keys("-k", "space")
    assert not any(audio_chunk())
    browser.keys("-k", "Return")
    browser.ctrl("t")
    browser.keys("-M", "ctrl", "-M", "shift", "-k", "s", "-m", "shift", "-m", "ctrl")
    assert any(audio_chunk())
    browser.ctrl("w")
    assert any(audio_chunk())
    browser.visit("fixtures/first-light.html")
    assert not any(audio_chunk())
    print("WAV output, pause, resume, background playback during sleep and stop on navigation passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env:
        root = Path(temp)
        sound = root / "audio.raw"
        env.update(XDG_DATA_HOME=temp, SDL_AUDIO_DRIVER="disk", SDL_AUDIO_DISK_OUTPUT_FILE=str(sound))
        with ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
            site.resources = samples(root)
            threading.Thread(target=site.serve_forever, daemon=True).start()
            try:
                with window(env, f"http://127.0.0.1:{site.server_port}/") as browser:
                    check(browser, sound)
            finally:
                site.shutdown()
