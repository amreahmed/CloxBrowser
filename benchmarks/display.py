"""Exercise live output-scale changes and UTF-8 selection in a private Sway session."""

import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from desktop import BROWSER, ROOT, display


def find_window(node, pid):
    if node.get("pid") == pid:
        return node["rect"]
    for child in node["nodes"] + node["floating_nodes"]:
        rect = find_window(child, pid)
        if rect:
            return rect


def check(env, runtime):
    def run(*args):
        return subprocess.check_output(args, env=env, timeout=5)

    def keys(*args):
        run("wtype", "-s", "50", *args, "-s", "80")

    def copy():
        keys("-M", "ctrl", "-k", "c", "-m", "ctrl")
        return run("wl-paste", "-n").decode()

    def output(*args):
        result = json.loads(run("swaymsg", "-r", "output", "HEADLESS-1", *args))
        assert result[0]["success"], result

    output("mode", "2560x1800")
    trace = runtime / "wayland.log"
    with trace.open("w") as log:
        app = subprocess.Popen([BROWSER, "fixtures/harbour.html"], cwd=ROOT,
                               stderr=log, env=dict(env, WAYLAND_DEBUG="client"))
    try:
        for index, scale in enumerate((1, 1.25, 1.5, 2, 1)):
            # The first buffer can be created before Popen returns.
            start = trace.stat().st_size if index else 0
            output("scale", str(scale))
            width, height = round(960 * scale), round(720 * scale)
            for _ in range(100):
                if app.poll() is not None:
                    raise RuntimeError(trace.read_text()[-1000:])
                with trace.open() as events:
                    events.seek(start)
                    if re.search(rf"create_buffer\(.*{width}, {height}, {width * 4},", events.read()):
                        break
                time.sleep(.05)
            else:
                raise TimeoutError(f"Expected a {width}x{height} shared buffer")
            time.sleep(.25)
            rect = find_window(json.loads(run("swaymsg", "-r", "-t", "get_tree")), app.pid)
            assert rect["width"] == 960 and rect["height"] == 720, rect
            if scale == 1.25:
                run("grim", "-g", "{x},{y} {width}x{height}".format(**rect),
                    "-s", str(scale), ROOT / "build/clox-harbour.png")
            keys("-M", "ctrl", "-k", "a", "-m", "ctrl")
            value = copy()
            assert "Meet Salma at رصيف النيل at 18:30." in value, value
            assert "موعد اللقاء مع Salma على رصيف النيل الساعة 18:30" in value, value
            keys("-k", "Escape", "-k", "Tab")
            assert copy() == "سلمى حسن · Salma Hassan"
            keys("-k", "Home", "-M", "shift", *(["-k", "Right"] * 4), "-m", "shift")
            assert copy() == "سلمى"
            keys("-k", "Escape")
            print(f"{scale:.0%}  {width}x{height}  page, field and substring passed", flush=True)
        keys("-M", "ctrl", "-k", "w", "-m", "ctrl")
        assert app.wait(timeout=4) == 0
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env:
        check(env, Path(temp))
