"""Compare loading 50 static articles immediately and restoring them on demand on Linux."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import shutil
from statistics import median
import subprocess
import tempfile
import time

from desktop import BROWSER, ROOT, SDL, display, latency, mappings, memory
from online import Browser
from restore import page_pixels


def sha(data):
    return hashlib.sha256(data).hexdigest()


def color(index):
    return f"2e{100 + index:02x}8e"


def fixture(index):
    header = f"<title>Tab {index}</title><h1 style='background: #{color(index)}; padding: 12px'>Tab {index}</h1>"
    return header + "<p>At sunrise the river turned silver.</p>" * 1000


def summary(trials):
    result = {}
    for mode in ("loaded", "lazy"):
        rows = [row for row in trials if row["mode"] == mode]
        start = [median(row["initial_pss_kib"]) for row in rows]
        end = [median(row["final_pss_kib"]) for row in rows]
        times = sorted(t for row in rows for t in row["switch_us"])
        result[mode] = dict(
            initial_kib=start, median_initial_kib=median(start),
            final_kib=end, median_final_kib=median(end), event_count=len(times),
            median_us=median(times), p95_us=times[math.ceil(len(times) * .95) - 1],
            maximum_us=times[-1],
        )
    pairs = list(zip(result["loaded"]["initial_kib"], result["lazy"]["initial_kib"]))
    result["paired_saving_kib"] = median(loaded - lazy for loaded, lazy in pairs)
    result["paired_saving_percent"] = median(100 * (loaded - lazy) / loaded for loaded, lazy in pairs)
    return result


def trial(env, runtime, pages, pair, mode, expected):
    binary = runtime / BROWSER.name
    sdl = runtime / "lib" / SDL.name
    trace = runtime / "wayland.log"
    profile = runtime / f"profile-{pair}-{mode}"
    flags = ["--lazy-restore"] if mode == "lazy" else []
    with trace.open("w") as log:
        app = subprocess.Popen([binary, *flags, *pages], stderr=log, cwd=ROOT,
                               env=dict(env, WAYLAND_DEBUG="client", XDG_DATA_HOME=str(profile)))
    proc = Path("/proc") / str(app.pid)
    ui = Browser(env, app)
    hashes, counts, times = [], [], []

    def verify(index):
        ppm = page_pixels(ui)
        digest = sha(ppm)
        count = ppm.count(bytes.fromhex(color(index)))
        if count <= 1000:
            raise RuntimeError(f"Missing header on {index}, {count} pixels")
        if digest != expected.setdefault(index, digest):
            raise RuntimeError(f"Page {index} differs from first session")
        hashes.append(digest)
        counts.append(count)

    try:
        for _ in range(200):
            if app.poll() is not None:
                raise RuntimeError(trace.read_text()[-1000:])
            if re.search(r"create_buffer\(.*960, 720, 3840,", trace.read_text()):
                break
            time.sleep(.05)
        else:
            raise TimeoutError("No 960x720 wl_shm buffer")
        time.sleep(.5)
        if str(sdl) not in (proc / "maps").read_text():
            raise RuntimeError("Expected the packaged SDL library")
        verify(49)
        initial = memory(proc)
        before = mappings(proc)
        for index in range(49):
            start = trace.stat().st_size
            ui.command("wtype", "-s", "20", "-M", "ctrl", "-k", "Tab", "-m", "ctrl", "-s", "50")
            with trace.open() as events:
                events.seek(start)
                times.append(latency(events.read(), 1)[0])
            verify(index)
        if len(set(hashes)) != 50:
            raise RuntimeError("Expected 50 distinct pages")
        final = memory(proc)
        after = mappings(proc)
        ui.command("swaymsg", "kill")
        if app.wait(timeout=5) != 0:
            raise RuntimeError("Browser exit failed")
        return dict(pair=pair, mode=mode, initial_pss_kib=initial, initial=before,
                    switch_us=times, final_pss_kib=final, final=after, page_sha256=hashes,
                    header_pixel_counts=counts)
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "build/phase5-restore.json")
    args = parser.parse_args()
    if args.sessions < 1:
        parser.error("Supply at least one paired session")
    method = dict(
        display="Headless Sway 1280x720, pixman, SDL Wayland 960x720, accessibility off.",
        startup="Alternate paired fresh profiles. 50 local paths, selected tab 49. "
                "Loaded opens all, lazy adds --lazy-restore. Auto-sleep off. OS caches retained.",
        pages="Tab i with unique h1 background #2e{100+i:02x}8e and 1000 identical static paragraphs.",
        memory="0.5 s after first 960x720 buffer verify initial page, then seven /proc/PID/smaps_rollup "
               "Pss samples at 150 ms intervals. Repeat after 49 Ctrl+Tabs. Require zero children. "
               "Median per launch then median of launch medians.",
        latency="One wtype Ctrl+Tab per switch, 20 ms pre and 50 ms post delays excluded. "
                "WAYLAND_DEBUG=client keyboard key press delivery to next wl_surface.commit, "
                "microseconds. Pooled median, nearest-rank p95 and max.",
        verification="grim PPM 0,120 1280x600 SHA-256 and expected header color count >1000 after "
                     "each page. Verify 50 distinct hashes exactly matching first run. "
                     "Order 49, 0 through 48.",
    )
    trials = []
    expected = {}
    with tempfile.TemporaryDirectory() as tmp, display(Path(tmp)) as env:
        runtime = Path(tmp)
        # Pin one executable and its matching SDL throughout the paired runs.
        (runtime / "lib").mkdir()
        binary = shutil.copy2(BROWSER, runtime / BROWSER.name)
        sdl = shutil.copy2(SDL, runtime / "lib" / SDL.name)
        pages = [runtime / f"tab-{i}.html" for i in range(50)]
        for index, page in enumerate(pages):
            page.write_text(fixture(index))
        data = dict(os=platform.platform(), browser_sha256=sha(binary.read_bytes()),
                    sdl_sha256=sha(sdl.read_bytes()), method=method,
                    sway=subprocess.check_output(["sway", "-v"], text=True).strip(),
                    fixture_sha256=[sha(page.read_bytes()) for page in pages], trials=trials)
        for pair in range(1, args.sessions + 1):
            modes = ["loaded", "lazy"] if pair % 2 else ["lazy", "loaded"]
            for mode in modes:
                row = trial(env, runtime, pages, pair, mode, expected)
                trials.append(row)
                print(pair, mode, median(row["initial_pss_kib"]), median(row["final_pss_kib"]),
                      median(row["switch_us"]), flush=True)
        data["summary"] = summary(trials)
        print(json.dumps(data["summary"], indent=2))
        args.output.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
