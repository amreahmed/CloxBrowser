"""Exercise a packaged Linux browser under a private, software-rendered Wayland display."""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
BROWSER = ROOT / "build/clox-browser"
SDL = ROOT / "build/lib/libSDL3.so.0"
FIXTURE = "<input value='Passenger'>" + "<p>At sunrise the river turned silver.</p>" * 1000


@contextlib.contextmanager
def display(runtime):
    config = runtime / "sway.conf"
    config.write_text('xwayland disable\noutput HEADLESS-1 mode 1280x720\ndefault_border none\n'
                      'for_window [title="Clox"] floating enable\n')
    env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime), WLR_BACKENDS="headless",
               WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER="pixman", SDL_VIDEO_DRIVER="wayland",
               CLOX_ACCESSIBILITY="0")
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "SWAYSOCK", "I3SOCK",
                "DBUS_SESSION_BUS_ADDRESS", "AT_SPI_BUS_ADDRESS", "LD_LIBRARY_PATH"):
        env.pop(key, None)
    compositor = subprocess.Popen(["sway", "-c", config], env=env, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            sockets = [path for path in runtime.glob("wayland-*") if path.is_socket()]
            ipc = next((path for path in runtime.glob("sway-ipc.*.sock") if path.is_socket()), None)
            if compositor.poll() is not None:
                raise RuntimeError("Headless Sway failed to start")
            if sockets and ipc:
                env["WAYLAND_DISPLAY"] = sockets[0].name
                env["SWAYSOCK"] = str(ipc)
                yield env
                return
            time.sleep(.03)
        raise TimeoutError("Private Wayland and Sway IPC sockets failed to start")
    finally:
        compositor.terminate()
        compositor.wait(timeout=5)


def timestamp_us(line):
    stamp = line[1:line.index("]")].strip()
    if ":" not in stamp:  # Older libwayland reports milliseconds.
        return round(float(stamp) * 1000)
    h, m, sec = stamp.split(":")
    return (int(h) * 3600 + int(m) * 60) * 1_000_000 + round(float(sec) * 1_000_000)


def latency(trace, count):
    """Pair Wayland keyboard delivery and the next submitted window frame."""
    pending = []
    samples = []
    for line in trace.splitlines():
        if re.search(r"wl_keyboard[#@]\d+\.key\(\d+, \d+, \d+, 1\)", line):
            pending.append(timestamp_us(line))
        if pending and re.search(r"wl_surface[#@]\d+\.commit\(\)", line):
            samples.append(timestamp_us(line) - pending.pop(0))
    if pending or len(samples) != count or min(samples) < 0:
        raise RuntimeError(f"Expected {count} key/frame pairs, got {len(samples)}")
    return samples


def memory(proc):
    # The desktop process is the whole browser for this local workload.
    if any(path.read_text().strip() for path in proc.glob("task/*/children")):
        raise RuntimeError("A child process would require group accounting")
    samples = []
    for _ in range(7):
        time.sleep(.15)
        rollup = (proc / "smaps_rollup").read_text()
        samples.append(int(re.search(r"^Pss:\s+(\d+)", rollup, re.M)[1]))
    return samples


def mappings(proc):
    """Split resident charges from virtual reservations, including the shared window buffers."""
    groups = {}
    for line in (proc / "smaps").read_text().splitlines():
        if re.match(r"^[a-f0-9]+-", line):
            fields = line.split(maxsplit=5)
            name = fields[5] if len(fields) == 6 else ""
            if name.startswith("/memfd:SDL"):
                group = "window"
            elif not name or name.startswith("["):
                group = "anonymous"
            else:
                group = "file"
            bucket = groups.setdefault(group, dict(size=0, pss=0, private_dirty=0))
        elif line.startswith(("Size:", "Pss:", "Private_Dirty:")):
            metric, kib, unit = line.split()
            assert unit == "kB"
            bucket[metric[:-1].lower()] += int(kib)
    if "window" not in groups:
        raise RuntimeError("No Wayland SDL shared mapping")
    devices = [str(fd.readlink()) for fd in (proc / "fd").iterdir()]
    status = (proc / "status").read_text()
    return dict(mappings_kib=groups, threads=int(re.search(r"^Threads:\s+(\d+)", status, re.M)[1]),
                peak_rss_kib=int(re.search(r"^VmHWM:\s+(\d+)", status, re.M)[1]),
                drm_fds=[path for path in devices if path.startswith("/dev/dri/")])


def trial(env, runtime, pages, count, repeat_close):
    def command(*args):
        return subprocess.check_output(args, env=env, timeout=30)

    def keys(*args):
        command("wtype", "-s", "50", *args, "-s", "60")

    def image():
        return hashlib.sha256(command("grim", "-t", "ppm", "-")).hexdigest()

    def measure(n, *args):
        start = trace.stat().st_size
        keys(*args)
        with trace.open() as events:
            events.seek(start)
            return latency(events.read(), n)

    trace = runtime / "wayland.log"
    with trace.open("w") as log:
        app = subprocess.Popen([BROWSER, *pages], stderr=log, cwd=ROOT,
                               env=dict(env, WAYLAND_DEBUG="client"))
    proc = Path("/proc") / str(app.pid)
    tabs = len(pages)
    try:
        for _ in range(200):
            if app.poll() is not None:
                raise RuntimeError(trace.read_text()[-1000:])
            if re.search(r"create_buffer\(.*960, 720, 3840,", trace.read_text()):
                break
            time.sleep(.05)
        else:
            raise TimeoutError("No 960x720 wl_shm buffer")
        time.sleep(.3)
        if str(SDL) not in (proc / "maps").read_text():
            raise RuntimeError("Expected the packaged SDL library")

        # Warm each path. Tab selects the original field value.
        keys("-k", "Tab", "a", "-k", "Escape", "-k", "Down", "-k", "Home", "-k", "Tab")
        typed = measure(count, "-d", "24", "x" * count)
        keys("-M", "ctrl", "-k", "a", "-k", "c", "-m", "ctrl")
        if command("wl-paste", "-n") != b"x" * count:
            raise RuntimeError("Input verification failed")
        keys("-k", "Escape")
        before = image()
        scroll = measure(count, *(["-k", "Down", "-s", "24"] * count))
        scrolled = image()
        keys("-k", "Home")
        if before == scrolled or image() != before:
            raise RuntimeError("Scroll did not round-trip to the original pixels")
        switch = measure(count, "-M", "ctrl", *(["-k", "Tab", "-s", "35"] * count), "-m", "ctrl")
        if tabs > 1 and count % tabs:
            keys("-M", "ctrl", *(["-k", "Tab", "-s", "35"] * (tabs - count % tabs)), "-m", "ctrl")
        if image() != before:
            raise RuntimeError("Tab switch lost the edited page")
        resident = memory(proc)
        loaded = mappings(proc)
        if tabs > 1:
            keys("-M", "ctrl", *(["-k", "w", "-s", "40"] * (tabs - 1)), "-m", "ctrl")
        after = memory(proc)
        remaining = mappings(proc)
        cycles = []
        if repeat_close:
            original = image()
            for i in range(5):
                keys("-M", "ctrl", *(["-k", "t", "-s", "45", "-k", "w", "-s", "45"] * 20), "-m", "ctrl")
                if image() != original:
                    raise RuntimeError("Opening and closing new tabs changed the first tab")
                cycles.append(dict(closes=(i + 1) * 20, pss_kib=memory(proc), **mappings(proc)))
        keys("-M", "ctrl", "-k", "w", "-m", "ctrl")
        if app.wait(timeout=4) != 0:
            raise RuntimeError("Browser failed to exit on last tab close")
        return dict(tabs=tabs, input_us=typed, scroll_us=scroll, switch_us=switch, loaded=loaded,
                    remaining=remaining, cycles=cycles,
                    resident_kib=resident, after_close_kib=after, top_sha256=before, scroll_sha256=scrolled)
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=5)
    parser.add_argument("--events", type=int, default=40)
    parser.add_argument("--output", type=Path, default=ROOT / "build/phase2-trials.json")
    args = parser.parse_args()
    if args.sessions < 1 or not 1 <= args.events <= 500:
        parser.error("Supply at least one session and 1 to 500 events")
    trials = []
    data = dict(os=platform.platform(), browser_sha256=hashlib.sha256(BROWSER.read_bytes()).hexdigest(),
                sdl_sha256=hashlib.sha256(SDL.read_bytes()).hexdigest(),
                sway=subprocess.check_output(["sway", "-v"], text=True).strip(),
                fixture_sha256=hashlib.sha256(FIXTURE.encode()).hexdigest(), trials=trials)
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env:
        pages = [Path(temp) / f"tab-{i}.html" for i in range(50)]
        for i, page in enumerate(pages):
            page.write_text(f"<title>Tab {i}</title>{FIXTURE}")
        for session in range(args.sessions):
            for n in ([1, 20, 50] if session % 2 == 0 else [50, 20, 1]):
                row = trial(env, Path(temp), pages[:n], args.events, n == 50 and session + 1 == args.sessions)
                trials.append(row)
                print("session", session + 1, "tabs", n, "medians",
                      {k: statistics.median(v) for k, v in row.items() if k.endswith(("_kib", "_us"))}, flush=True)
                args.output.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
