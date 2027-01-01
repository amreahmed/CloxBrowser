"""Compare resident tabs under private Wayland, using one Linux cgroup per launch."""

import argparse
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
import threading
import time
import uuid

from desktop import BROWSER, ROOT, SDL, display
from memory import _memory
from online import Browser, children, rss


TEXT = "<p>At sunrise the river turned silver. A boat passed the station.</p>" * 50
STATIC = "<h1>Station ready</h1>"
INTERACTIVE = """<h1 id="result">Waiting</h1><input id="name"><button>Reserve</button>
<script>
const result = document.getElementById('result');
const field = document.getElementById('name');
result.textContent = 'Station ready';
field.addEventListener('input', () => {
    result.textContent = 'Passenger ' + field.value;
});
</script>"""
PAGES = {"static": STATIC, "interactive": INTERACTIVE}
CHROME_FLAGS = ["--no-first-run", "--no-default-browser-check", "--ozone-platform=wayland"]
FIREFOX_PREFS = """user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);
"""


def page(workload, index):
    source = f"<!doctype html><title>Journey {index}</title>{PAGES[workload]}{TEXT}"
    return source.encode()


class Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path not in self.server.paths:
            self.send_error(404)
            return
        data = page(self.server.workload, self.server.paths[self.path])
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        self.server.served.add(self.path)


@contextlib.contextmanager
def site(workload, tabs):
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        server.workload = workload
        server.paths = {f"/journey/{i}": i for i in range(tabs)}
        server.served = set()
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def command(browser, binary, profile):
    if browser == "chrome":
        return [binary, f"--user-data-dir={profile}", *CHROME_FLAGS]
    if browser == "firefox":
        (profile / "user.js").write_text(FIREFOX_PREFS)
        return [binary, "-no-remote", "-profile", profile]
    return [binary]


def scope_of(pid, unit):
    name = Path(f"/proc/{pid}/cgroup").read_text().strip().removeprefix("0::/")
    path = Path("/sys/fs/cgroup") / name
    if path.name != unit:
        raise RuntimeError(f"Expected isolated scope {unit}, found {path}")
    return path


@contextlib.contextmanager
def launch(env, profile, args):
    unit = "clox-resident-" + uuid.uuid4().hex + ".scope"
    # systemd-run needs the regular session bus. Switch to the private display at exec.
    removed = sorted(os.environ.keys() - env.keys())
    changes = [f"{key}={value}" for key, value in env.items() if os.environ.get(key) != value]
    cmd = ["systemd-run", "--user", "--scope", "--quiet", f"--unit={unit}", "--",
           "env", *[f"--unset={key}" for key in removed], *changes, *args]
    with (profile / "stderr").open("w+") as errors:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=errors)
        try:
            yield Browser(env, proc), unit
        except Exception:
            errors.seek(0)
            print(errors.read()[-1000:], flush=True)
            raise
        finally:
            subprocess.run(["systemctl", "--user", "stop", unit], stderr=subprocess.DEVNULL,
                           timeout=10)
            proc.wait(timeout=5)


def scope_pids(scope):
    return {int(item) for path in scope.rglob("cgroup.procs")
            for item in path.read_text().split()}


def sample(scope):
    pids = scope_pids(scope)
    if not pids:
        raise RuntimeError("Browser scope became empty")
    readable = 0
    restricted = 0
    restricted_rss = 0
    exited = 0
    for pid in pids:
        try:
            try:
                readable += _memory(pid)[0]
            except PermissionError:
                restricted_rss += rss(pid) * 1024
                restricted += 1
        except (ProcessLookupError, FileNotFoundError):
            exited += 1
    changed = pids != scope_pids(scope)
    charges = dict(line.split() for line in (scope / "memory.stat").read_text().splitlines())
    cpu = dict(line.split() for line in (scope / "cpu.stat").read_text().splitlines())
    swap = scope / "memory.swap.current"
    return dict(processes=len(pids), restricted=restricted, exited=exited,
                cgroup_cpu_us=int(cpu["usage_usec"]),
                changed=changed, pss_bytes=None if restricted or exited or changed else readable,
                readable_pss_bytes=readable, restricted_rss_bytes=restricted_rss,
                cgroup_bytes=int((scope / "memory.current").read_text()),
                cgroup_peak_bytes=int((scope / "memory.peak").read_text()),
                cgroup_swap_bytes=int(swap.read_text()) if swap.exists() else None,
                cgroup_anon_bytes=int(charges["anon"]), cgroup_file_bytes=int(charges["file"]))


def trial(row, binary, env, options):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        profile = root / "profile"
        profile.mkdir()
        env = dict(env, XDG_DATA_HOME=str(root / "data"), XDG_CACHE_HOME=str(root / "cache"),
                   XDG_CONFIG_HOME=str(root / "config"), MOZ_ENABLE_WAYLAND="1")
        args = command(row["browser"], binary, profile)
        with site(row["workload"], row["tabs"]) as server:
            args.extend(f"http://127.0.0.1:{server.server_port}{path}" for path in server.paths)
            start = time.monotonic()
            with launch(env, root, args) as (browser, unit):
                while len(server.served) < row["tabs"]:
                    if browser.proc.poll() is not None:
                        raise RuntimeError(f"Browser exited with {browser.proc.returncode}")
                    if time.monotonic() - start > options.timeout:
                        raise TimeoutError(f"Served {len(server.served)} of {row['tabs']} tabs")
                    time.sleep(.05)
                row["served"] = len(server.served)
                row["served_seconds"] = round(time.monotonic() - start, 3)
                browser.expect("Station ready")
                # Clox initially floats on the desktop.py display. Give every browser
                # the entire output, retaining each application's own toolbar height.
                browser.command("swaymsg", "floating", "disable")
                tree = json.loads(browser.command("swaymsg", "-r", "-t", "get_tree"))
                nodes = [tree]
                while nodes:
                    node = nodes.pop()
                    if node["focused"]:
                        rect = node["rect"]
                        row["window"] = [rect["width"], rect["height"]]
                        break
                    nodes.extend(node["nodes"] + node["floating_nodes"])
                if row.get("window") != [1280, 720]:
                    raise RuntimeError(f"Unexpected window geometry {row.get('window')}")
                if row["workload"] == "interactive":
                    browser.keys("-k", "Tab", "Ada", "-k", "Tab", "-k", "Escape")
                    browser.expect("Passenger Ada")
                row["verified_seconds"] = round(time.monotonic() - start, 3)
                scope = scope_of(browser.proc.pid, unit)
                time.sleep(options.settle)
                # A successful HTTP response alone does not prove that Clox
                # kept the script and input state of each interactive tab.
                renderers = set()
                if row["browser"] == "clox" and row["workload"] == "interactive":
                    renderers = set(children(browser.proc.pid))
                    row["live_renderers"] = len(renderers)
                    if len(renderers) != row["tabs"]:
                        raise RuntimeError(f"Expected {row['tabs']} renderers, got {len(renderers)}")
                    if not renderers <= scope_pids(scope):
                        raise RuntimeError("A renderer is outside the measured scope")
                samples = []
                for i in range(options.samples):
                    if i:
                        time.sleep(options.interval)
                    # Short-lived utility processes can exit mid-read. Retry that
                    # reading rather than attributing their partial sum to PSS.
                    for attempt in range(5):
                        reading = sample(scope)
                        if not reading["changed"] and not reading["exited"]:
                            break
                    reading["retries"] = attempt
                    samples.append(reading)
                row["samples"] = samples
                if renderers and set(children(browser.proc.pid)) != renderers:
                    raise RuntimeError("Interactive renderer set changed during measurement")
                if browser.proc.poll() is not None:
                    raise RuntimeError(f"Browser exited with {browser.proc.returncode}")
                for key in ("pss_bytes", "cgroup_bytes"):
                    values = [item[key] for item in samples]
                    row[key] = None if None in values else statistics.median(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clox", type=Path, default=BROWSER)
    parser.add_argument("--firefox", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, default=Path("/opt/google/chrome/chrome"))
    parser.add_argument("--browsers", nargs="+", choices=["clox", "chrome", "firefox"],
                        default=["clox", "chrome", "firefox"])
    parser.add_argument("--workloads", nargs="+", choices=PAGES, default=list(PAGES))
    parser.add_argument("--tabs", nargs="+", type=int, default=[1, 5, 20, 50, 100])
    parser.add_argument("--sessions", type=int, default=5)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--interval", type=float, default=.15)
    parser.add_argument("--settle", type=float, default=1)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output", type=Path, default=ROOT / "build/phase5-resident.json")
    options = parser.parse_args()
    if min(options.tabs + [options.sessions, options.samples]) < 1:
        parser.error("Tab counts, sessions and samples must be positive")
    if options.timeout <= 0 or options.settle < 0 or options.interval < 0:
        parser.error("Use a positive timeout and nonnegative settle and interval times")
    binaries = {name: getattr(options, name).resolve() for name in options.browsers}
    metadata = {}
    for name, binary in binaries.items():
        version = None
        if name != "clox":
            version = subprocess.check_output([binary, "--version"], text=True).strip()
        with binary.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        metadata[name] = dict(path=str(binary), version=version, sha256=digest)
        if name == "clox" and (binary.parent / "lib" / SDL.name).is_file():
            with (binary.parent / "lib" / SDL.name).open("rb") as file:
                metadata[name]["sdl_sha256"] = hashlib.file_digest(file, "sha256").hexdigest()
        if name == "firefox" and (binary.parent / "libxul.so").is_file():
            with (binary.parent / "libxul.so").open("rb") as file:
                metadata[name]["libxul_sha256"] = hashlib.file_digest(file, "sha256").hexdigest()
    fixtures = {name: hashlib.sha256(page(name, 0)).hexdigest() for name in options.workloads}
    report = dict(platform=platform.platform(), binaries=metadata, fixture_sha256=fixtures,
                  sway=subprocess.check_output(["sway", "-v"], text=True).strip(),
                  options=vars(options), chrome_flags=CHROME_FLAGS, firefox_prefs=FIREFOX_PREFS,
                  trials=[])
    with tempfile.TemporaryDirectory() as runtime, display(Path(runtime)) as env:
        for session in range(options.sessions):
            for tabs in options.tabs:
                for workload in options.workloads:
                    index = (session + len(report["trials"]) // len(binaries)) % len(binaries)
                    for name in options.browsers[index:] + options.browsers[:index]:
                        row = dict(session=session + 1, tabs=tabs, workload=workload, browser=name)
                        print(session + 1, tabs, workload, name, flush=True)
                        try:
                            trial(row, binaries[name], env, options)
                            print(row["samples"][-1], flush=True)
                        except Exception as exc:
                            row["failure"] = repr(exc)
                            print(row["failure"], flush=True)
                        report["trials"].append(row)
                        tmp = options.output.with_suffix(".json.tmp")
                        tmp.write_text(json.dumps(report, indent=2, default=str) + "\n")
                        tmp.replace(options.output)
    if any("failure" in row for row in report["trials"]):
        raise SystemExit("At least one launch failed")


if __name__ == "__main__":
    main()
