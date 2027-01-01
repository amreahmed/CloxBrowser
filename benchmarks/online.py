"""Drive the packaged Linux browser against two controlled HTTP origins."""

import argparse
import contextlib
import fcntl
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import signal
import ssl
import subprocess
import tempfile
import threading
import time

from desktop import BROWSER, ROOT, display
from transport import make_certificates


PAGE = """<!doctype html><title>Check in</title>
<link rel=stylesheet href="/color.css"><script src="/page.js"></script>
<h1 id="status">Waiting</h1>
<form action="/confirm" method="post">
<input name="name" id="name" required><button>Check in</button></form>"""
SCRIPT = """
localStorage.setItem('port', 'Cairo');
sessionStorage.setItem('seat', '12');
const status = document.getElementById('status');
status.textContent = 'Loaded';
setTimeout(() => { status.textContent = 'Ready'; }, 50);
const passenger = document.getElementById('name');
passenger.addEventListener('input', () => {
    status.textContent = 'Hello ' + passenger.value;
});
"""
STATE = """<p id="result">No storage</p><script>
document.getElementById('result').textContent =
    'Data ' + localStorage.getItem('port') + ' ' + sessionStorage.getItem('seat');
</script>"""
MICROTASKS = """<p id="result">Waiting</p><button>Run</button><script>
const result = document.getElementById('result');
let order = '';
setTimeout(() => { result.textContent = order + ' timer'; }, 0);
Promise.resolve('first').then(value => {
    order += ' ' + value;
    return value + '-chained';
}).then(value => { order += ' ' + value; });
queueMicrotask(() => { order += ' queued'; });
order = 'sync';
document.querySelector('button').addEventListener('click', () => {
    let message = 'before';
    const first = Promise.race([Promise.resolve('A'), 'B']);
    const outcomes = Promise.allSettled([Promise.reject('offline')]);
    const delayed = new Promise(resolve => {
        setTimeout(() => { resolve('ready'); }, 20);
    });
    Promise.all([first, outcomes, delayed]).then(values => {
        result.textContent = message + ' ' + values[0] + ' ' + values[1][0].reason + ' ' + values[2];
    });
    message = 'After click';
});
</script>"""


class Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, text, mime="text/html", status=200, **headers):
        data = gzip.compress(text.encode())
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Encoding", "gzip")
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass

    def do_GET(self):
        site = self.server
        site.requests.append((self.path, self.headers.get("Cookie")))
        if self.path == "/start":
            self.respond("", status=302, Location="/form", **{"Set-Cookie": "trip=7; Path=/; HttpOnly"})
        elif self.path == "/form":
            self.respond(PAGE)
        elif self.path in ("/color.css", "/page.js"):
            try:
                site.assets.wait(4)
            except threading.BrokenBarrierError:
                self.respond("", status=500)
                return
            if self.path.endswith(".css"):
                self.respond("h1 {background: #123abc; padding: 8px}", "text/css")
            else:
                self.respond(SCRIPT, "text/javascript")
        elif self.path == "/state":
            self.respond(STATE)
        elif self.path == "/microtasks":
            self.respond(MICROTASKS)
        elif self.path in ("/sections", "/reader-sections"):
            headers = {}
            if self.path == "/reader-sections":
                headers["Content-Security-Policy"] = "default-src 'none'"
            rows = "".join(f"<p>Paragraph {i}</p>" for i in range(40))
            self.respond(f"""<h1>Article {self.path}</h1><p>Introduction</p>
                <p><a href="#notes">Read the notes</a></p>
                {rows}<h2 id="notes">Notes</h2>""", **headers)
        elif self.path == "/policy":
            self.respond("<h1>Reader only</h1>" + PAGE,
                         **{"Content-Security-Policy": "default-src 'none'"})
        elif self.path == "/policy-active":
            policy = "default-src 'none'; script-src 'self'; style-src 'self'"
            if site.origin.startswith("https://"):
                policy = (f"default-src 'none'; script-src blob: {site.origin}/; "
                          f"style-src {site.origin}; img-src https://other.example; block-all-mixed-content")
            self.respond("""<main><h1 id="result" class="status" style="display:none">Waiting</h1></main>
                <style>h1 {background: #a7193c}</style>
                <link rel="stylesheet" href="/theme.css"><img src="/denied.png">
                <script src="/status.js"></script>
                <script>document.getElementById('result').textContent = 'Inline ran';</script>""",
                         **{"Content-Security-Policy": policy})
        elif self.path == "/policy-nonce":
            nonce = "Q2xveE5vbmNlVGVzdDEyMw=="
            policy = f"script-src 'nonce-{nonce}' 'strict-dynamic' 'unsafe-inline' http: https:; style-src 'none'"
            # Match a search page's 92,780 inline bytes. Each source contributes to the result.
            parts = [
                (81, "const result = document.getElementById('result');"),
                (92, "let message = 'Matching';"),
                (65_020, "message += ' nonce';"),
                (27_351, "message += ' ran';"),
                (236, "result.textContent = message;"),
            ]
            scripts = "".join(f'<script nonce="{nonce}">{code.rjust(size)}</script>' for size, code in parts)
            self.respond(f"""<style>p {{ display: none }}</style><p id="result">Waiting</p>
                {scripts}
                <script nonce="{nonce.lower()}">document.getElementById('result').textContent = 'Wrong case ran';</script>
                <script>document.getElementById('result').textContent = 'Missing nonce ran';</script>
                <script src="/blocked-by-nonce.js"></script>""",
                         **{"Content-Security-Policy": policy})
        elif self.path == "/theme.css":
            self.respond("main > h1.status { background: #247b59; padding: 8px }", "text/css")
        elif self.path in ("/status.js", "/blocked-by-nonce.js"):
            script = """const source = document.querySelector('#missing')?.textContent ?? 'External';
                document.getElementById('result').textContent = `${source} ran`;"""
            self.respond("/*" + "x" * 20000 + "*/" + script, "text/javascript")
        elif self.path in ("/oversized-script", "/missing-script"):
            self.respond(f"""<p id="result">Static result</p>
                <script>document.getElementById('result').textContent = 'Earlier script ran';</script>
                <script src="{self.path}.js"></script>
                <link rel="stylesheet" href="/theme.css">""")
        elif self.path == "/oversized-script.js":
            # The gzip transfer fits, but decoding exceeds the script limit by one byte.
            self.respond(" " * 65_537, "text/javascript")
        elif self.path == "/password":
            self.respond('<p>HTTP only</p><form method="post"><input type="password"></form>' + PAGE)
        elif self.path == "/secure":
            self.respond("""<p>Secure form</p><form action="/submit" method="post">
                <input type="password" name="sample" required><button>Send</button></form>""",
                         **{"Set-Cookie": "__Host-trip=8; Path=/; Secure; HttpOnly"})
        elif self.path == "/blocked":
            self.respond(f"""<p>Missing script</p><script src="{site.other}/third-party"></script>
                <link rel="stylesheet" href="/bounce">
                <form action="/unexpected"><button>Submit</button></form>""")
        elif self.path == "/foreign-form":
            self.respond(f"""<p>Stay here</p>
                <form action="{site.other}/collect"><button>Submit</button></form>""")
        elif self.path == "/bounce":
            self.respond("", status=302, Location=site.other + "/third-party")
        elif self.path == "/slow":
            site.waiting.set()
            site.resume.wait(4)
            self.respond("<h1>Cancelled</h1>", **{"Set-Cookie": "unexpected=1; Path=/"})
        elif self.path == "/search":
            padding = "x" * (1024 * 1024)
            self.respond(f"""<script>/*{padding}*/</script><h1>Search articles</h1>
                <form action="/search" method="GET">
                <input type="hidden" name="source" value="omit">
                <input name="q">
                <input type="submit" name="btnG" value="Search">
                <input type="submit" name="btnI" value="Surprise me">
                <input type="hidden" name="extra" value="omit"></form>""")
        elif self.path == "/search?q=two+words":
            self.respond("<p>Search received</p>" + STATE)
        elif self.path == "/post-search":
            self.respond("""<h1>Find articles</h1><form action="/results" method="post">
                <input name="q" required><button>Search</button></form>""")
        elif self.path == "/first-article":
            self.respond("<h1>First article</h1>")
        elif self.path == "/second-article":
            self.respond("""<h1>Second article</h1><p id="status">Waiting</p><script>
                document.getElementById('status').textContent = sessionStorage.getItem('resultClick');
                </script>""")
        else:
            self.respond("Missing", status=404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.submissions.append((self.path, self.headers.get("Origin"),
                                        self.headers.get("Cookie"), body))
        if self.path == "/results":
            self.respond("""<h1>Results for two words</h1>
                <p><a href="/first-article">Read one</a></p>
                <p><a id="second" href="/second-article">Read two</a></p>
                <script>
                document.getElementById('second').addEventListener('click', () => {
                    sessionStorage.setItem('resultClick', 'Second result clicked');
                });
                </script>""")
            return
        self.respond("""<p>Confirmed</p><form action="/search?old=value">
            <input name="q"><button>Search</button></form>""" + STATE)


@contextlib.contextmanager
def site(certs=None):
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        scheme = "http"
        if certs:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certs / "good.pem", certs / "good.key")
            server.socket = context.wrap_socket(server.socket, server_side=True)
            scheme = "https"
        server.origin = f"{scheme}://127.0.0.1:{server.server_port}"
        server.assets = threading.Barrier(2)
        server.waiting = threading.Event()
        server.resume = threading.Event()
        server.requests = []
        server.submissions = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.resume.set()
            server.shutdown()
            thread.join()


def children(pid):
    return [int(item) for f in Path(f"/proc/{pid}/task").glob("*/children")
            for item in f.read_text().split()]


def rss(pid):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    raise RuntimeError(f"Process {pid} stopped")


class Browser:
    def __init__(self, env, proc):
        self.env = env
        self.proc = proc

    def command(self, *args):
        if self.proc.poll() is not None:
            raise RuntimeError(f"Unexpected browser exit {self.proc.returncode}")
        return subprocess.check_output(args, env=self.env, timeout=5, stderr=subprocess.DEVNULL)

    def keys(self, *args):
        self.command("wtype", "-s", "35", *args, "-s", "75")

    def ctrl(self, key):
        self.keys("-M", "ctrl", "-k", key, "-m", "ctrl")

    def visit(self, url):
        self.keys("-M", "ctrl", "-k", "l", "-m", "ctrl", url, "-k", "Return")

    def expect(self, value):
        deadline = time.monotonic() + 6
        text = ""
        while time.monotonic() < deadline:
            self.keys("-M", "ctrl", "-k", "a", "-k", "c", "-m", "ctrl")
            try:
                text = self.command("wl-paste", "-n").decode()
            except subprocess.CalledProcessError:
                continue
            if value in text:
                return
        raise AssertionError(f"Expected {value!r}, saw {text[:300]!r}")

    def worker(self):
        workers = children(self.proc.pid)
        assert len(workers) == 1, workers
        return workers[0]


@contextlib.contextmanager
def window(env, *args, launcher=()):
    proc = subprocess.Popen([*launcher, BROWSER, *args], cwd=ROOT, env=env)
    try:
        time.sleep(.35)
        browser = Browser(env, proc)
        yield browser
        browser.ctrl("w")
        assert proc.wait(timeout=4) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def check_search(ui, server):
    before = len(server.requests)
    posts = len(server.submissions)
    ui.visit(server.origin + "/search")
    ui.expect("Search articles")
    ui.keys("-k", "Tab", "two words", "-k", "Return")
    ui.expect("Search received")
    paths = [path for path, _ in server.requests[before:]]
    assert paths == ["/search", "/search?q=two+words"], paths
    assert len(server.submissions) == posts


def check_post_history(ui, server):
    before = len(server.requests)
    posts = len(server.submissions)
    ui.visit(server.origin + "/post-search")
    ui.expect("Find articles")
    ui.keys("-k", "Tab", "two words", "-k", "Return")
    ui.expect("Results for two words")
    ui.keys("-k", "Tab", "-k", "Return")
    ui.expect("First article")
    ui.keys("-P", "Alt_L", "-k", "Left", "-p", "Alt_L")
    ui.expect("Results for two words")
    # The second link's click handler must still run on the restored page.
    ui.keys("-k", "Tab", "-k", "Tab", "-k", "Return")
    ui.expect("Second article")
    ui.expect("Second result clicked")
    paths = [path for path, _ in server.requests[before:]]
    submissions = [(path, body) for path, _, _, body in server.submissions[posts:]]
    assert paths == ["/post-search", "/first-article", "/second-article"], paths
    assert submissions == [("/results", b"q=two+words")], submissions
    print("Back restored interactive POST search results without replaying the request")


def check_fragments(ui, server):
    def viewport():
        # Exclude the address bar and history buttons from the comparison.
        return ui.command("grim", "-g", "0,120 1280x600", "-t", "ppm", "-")

    for path in ("/sections", "/reader-sections"):
        before = len(server.requests)
        ui.visit(server.origin + path)
        ui.expect(f"Article {path}")
        # The last heading is so close to the bottom that End gives its exact viewport.
        ui.keys("-k", "Escape", "-k", "End")
        notes = viewport()
        ui.keys("-k", "Home", "-k", "Down")
        start = viewport()
        assert start != notes, path
        ui.keys("-k", "Tab", "-k", "Return")
        assert viewport() == notes, f"Did not jump to {path}#notes"
        ui.keys("-P", "Alt_L", "-k", "Left", "-p", "Alt_L")
        assert viewport() == start, f"Back lost the scroll position on {path}"
        ui.keys("-P", "Alt_L", "-k", "Right", "-p", "Alt_L")
        assert viewport() == notes, f"Forward lost the section on {path}"
        paths = [request for request, _ in server.requests[before:]]
        assert paths == [path], paths
    print("Active and Reader section links restored scroll on Back and Forward with one request per page")


def check_microtasks(ui, server):
    ui.visit(server.origin + "/microtasks")
    ui.expect("sync first queued first-chained timer")
    ui.keys("-k", "Tab", "-k", "Return")
    ui.expect("After click A offline ready")
    print("Promise chains, array combinators, microtask order and delayed click resolution passed")


def check_policy(ui, server, cookie):
    before = len(server.requests)
    ui.visit(server.origin + "/policy-active")
    ui.expect("External ran")
    ui.keys("-k", "Escape")
    assert ui.command("grim", "-t", "ppm", "-").count(bytes.fromhex("247b59")) > 1000
    assert sorted(server.requests[before:]) == [
        ("/policy-active", cookie), ("/status.js", cookie), ("/theme.css", cookie)]
    before = len(server.requests)
    ui.visit(server.origin + "/policy-nonce")
    ui.expect("Matching nonce ran")
    assert server.requests[before:] == [("/policy-nonce", cookie)], server.requests[before:]


def check_script_budget(ui, server):
    for path, expected in [("/oversized-script", "Static result"), ("/missing-script", "Earlier script ran")]:
        before = len(server.requests)
        ui.visit(server.origin + path)
        ui.expect(expected)
        paths = [request for request, _ in server.requests[before:]]
        assert paths[0] == path and sorted(paths[1:]) == [path + ".js", "/theme.css"], paths


def check(env, first, second):
    first.other = second.origin
    url = first.origin
    profile = Path(env["XDG_DATA_HOME"]) / "clox-browser/storage.json"
    with window(env, url + "/start") as ui:
        ui.expect("Ready")
        assert all((path, "trip=7") in first.requests for path in ("/form", "/color.css", "/page.js"))
        ui.keys("-k", "Escape")
        assert ui.command("grim", "-t", "ppm", "-").count(bytes.fromhex("123abc")) > 1000
        worker = ui.worker()
        print(f"RSS in KiB, browser {rss(ui.proc.pid)}, active renderer {rss(worker)}", flush=True)
        os.kill(worker, signal.SIGKILL)
        time.sleep(.75)
        assert not children(ui.proc.pid)
        ui.expect("Ready")
        ui.ctrl("r")
        ui.expect("Ready")
        assert ui.worker() != worker
        ui.keys("-k", "Escape", "-k", "Tab", "Ada")
        ui.keys("-k", "Escape")
        ui.expect("Hello Ada")
        ui.keys("-k", "Tab", "-k", "Return")
        ui.expect("Confirmed")
        ui.expect("Data Cairo 12")
        assert first.submissions == [("/confirm", url, "trip=7", b"name=Ada")], first.submissions
        confirmation = ui.worker()
        ui.keys("-k", "Tab", "two words", "-k", "Return")
        ui.expect("Search received")
        assert ui.worker() == confirmation
        print("Redirect, cookie, concurrent CSS/JS, timer, crash recovery, input, POST and GET passed")
        ui.ctrl("t")
        ui.visit(url + "/state")
        ui.expect("Data Cairo null")
        ui.visit(second.origin + "/state")
        ui.expect("Data null null")
        assert second.requests == [("/state", None)], second.requests
        ui.ctrl("w")
        ui.expect("Data Cairo 12")
        ui.visit(url + "/blocked")
        ui.expect("Missing script")
        ui.keys("-k", "Tab", "-k", "Return")
        ui.expect("Missing script")
        assert ("/bounce", "trip=7") in first.requests
        ui.visit(url + "/foreign-form")
        ui.expect("Stay here")
        ui.keys("-k", "Tab", "-k", "Return")
        ui.expect("Stay here")
        assert all(not path.startswith("/unexpected") for path, _ in first.requests)
        assert second.requests == [("/state", None)] and not second.submissions
        for path, text in [("/policy", "Reader only"), ("/password", "HTTP only")]:
            before = len(first.requests)
            ui.visit(url + path)
            ui.expect(text)
            assert first.requests[before:] == [(path, "trip=7")]
            assert ui.worker() == confirmation
        check_policy(ui, first, "trip=7")
        check_script_budget(ui, first)
        print("Tab and origin separation, blocked form, resource redirects and reader policies passed")
        ui.visit(url + "/slow")
        assert first.waiting.wait(2)
        ui.keys("-k", "Escape")
        first.resume.set()
        ui.visit(url + "/state")
        ui.expect("Data Cairo 12")
        assert first.requests[-1] == ("/state", "trip=7")
    saved = profile.read_bytes()
    assert b"Cairo" in saved and b"trip=7" not in saved and b"seat" not in saved
    with window(env, "--private", url + "/state") as ui:
        ui.expect("Data null null")
        ui.visit(url + "/form")
        ui.expect("Ready")
        ui.visit(url + "/state")
        ui.expect("Data Cairo 12")
        assert first.requests[-1] == ("/state", None)
        check_search(ui, first)
        check_post_history(ui, first)
        ui.worker()
        ui.keys("-M", "ctrl", "-M", "shift", "-k", "Delete", "-m", "shift", "-m", "ctrl")
        assert not children(ui.proc.pid)
        check_fragments(ui, first)
        check_microtasks(ui, first)
    assert profile.read_bytes() == saved
    with window(env, url + "/state") as ui:
        ui.expect("Data Cairo null")
        assert first.requests[-1] == ("/state", None)
        ui.visit(url + "/start")
        ui.expect("Ready")
        ui.keys("-M", "ctrl", "-M", "shift", "-k", "Delete", "-m", "shift", "-m", "ctrl")
        ui.visit(url + "/state")
        ui.expect("Data null null")
        assert first.requests[-1] == ("/state", None)
    assert b"Cairo" not in profile.read_bytes()
    print("Cancellation, persistent local storage, private mode, session expiry and site data clearing passed")
    with profile.with_name("storage.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with window(env, url + "/form") as ui:
            ui.expect("Ready")
        assert b"Cairo" not in profile.read_bytes()
    profile.write_bytes(b"invalid JSON")
    with window(env, url + "/form") as ui:
        ui.expect("Ready")
    assert profile.read_bytes() == b"invalid JSON"
    print("Locked and malformed profiles preserved")


def check_tls(env, certs):
    # Only the child sees this temporary CA bundle. Use a synthetic value.
    make_certificates(certs)
    bundle = Path("/etc/ssl/certs/ca-certificates.crt").resolve(strict=True)
    launcher = ["bwrap", "--bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                "--ro-bind", certs / "root.pem", bundle]
    with site(certs) as server:
        with window(env, "--private", server.origin + "/secure", launcher=launcher) as ui:
            ui.expect("Secure form")
            ui.keys("-k", "Tab", "demo42")
            ui.keys("-M", "ctrl", "-k", "a", "-k", "c", "-m", "ctrl")
            assert "demo42" not in ui.command("wl-paste", "-n").decode()
            ui.keys("-k", "Return")
            ui.expect("Confirmed")
            assert server.submissions == [
                ("/submit", server.origin, "__Host-trip=8", b"sample=demo42")
            ], server.submissions
            check_policy(ui, server, "__Host-trip=8")
            check_script_budget(ui, server)
            check_search(ui, server)
            check_post_history(ui, server)
            check_fragments(ui, server)
            check_microtasks(ui, server)
    print("Verified HTTPS form, protected clipboard, Secure cookie and same-origin POST passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tls", action="store_true", help="also run the bwrap-isolated HTTPS form test")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env, site() as first, site() as second:
        env["XDG_DATA_HOME"] = str(Path(temp) / "data")
        check(env, first, second)
        if args.tls:
            check_tls(env, Path(temp))
