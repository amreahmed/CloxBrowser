"""Exercise lazy restore, wake failure and protection through the Linux desktop UI."""

import contextlib
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from desktop import BROWSER, ROOT, display
from online import Browser, Site, children


class Articles(Site):
    def do_GET(self):
        requests = self.server.requests
        requests.append(self.path)
        if self.path == "/1" and requests.count("/1") == 1:
            self.respond("Offline", status=503)
            return
        field = '<input value="empty">' if self.path == "/2" else ""
        rows = "".join(f"<p>Row {index}</p>" for index in range(40))
        self.respond(f"<title>Article {self.path}</title><p>Heading {self.path}</p>{field}{rows}")


@contextlib.contextmanager
def session_window(env, *args):
    proc = subprocess.Popen([BROWSER, *args], cwd=ROOT, env=env)
    try:
        ui = Browser(env, proc)
        yield ui
        # Closing tabs one by one would wake the next page on each close.
        ui.command("swaymsg", "kill")
        assert proc.wait(timeout=5) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def expect_page(ui, index):
    ui.command("wl-copy", "--clear")
    ui.expect(f"Heading /{index}\n")
    ui.keys("-k", "Escape")


def page_pixels(ui):
    # Exclude the tab strip and address bar. The renderer fills the last
    # 600 rows of the private 1280 by 720 display.
    return ui.command("grim", "-g", "0,120 1280x600", "-t", "ppm", "-")


def panel_action(ui, row):
    # No back/forward history, so F6 twice focuses Reload.
    ui.keys("-k", "F6", "-k", "F6", "-k", "Tab", "-k", "Tab", "-k", "Return",
            *(["-k", "Down"] * row), "-k", "Return")


def wait_for_profile(ui, profile, *, saved):
    # wtype can exit before Clox handles Return or finishes writing the JSON.
    deadline = time.monotonic() + 5
    while True:
        if ui.proc.poll() is not None:
            raise RuntimeError(f"Unexpected browser exit {ui.proc.returncode}")
        if saved:
            try:
                return json.loads(profile.read_text())
            except (FileNotFoundError, json.JSONDecodeError) as error:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Waiting for a complete session at {profile}") from error
        elif not profile.exists():
            return
        elif time.monotonic() >= deadline:
            raise TimeoutError(f"Waiting for removal of {profile}")
        time.sleep(.02)


def ctrl_shift(ui, key):
    ui.keys("-M", "ctrl", "-M", "shift", "-k", key, "-m", "shift", "-m", "ctrl")


def check(env, server):
    urls = [f"http://127.0.0.1:{server.server_port}/{i}" for i in range(50)]
    requests = server.requests
    profile = Path(env["XDG_DATA_HOME"]) / "clox-browser/tabs.json"
    with session_window(env, "--lazy-restore", *urls) as ui:
        expect_page(ui, 49)
        assert requests == ["/49"], requests
        ui.ctrl("Tab")
        expect_page(ui, 0)
        top = page_pixels(ui)
        ui.keys("-k", "Down", "-k", "Down")
        scrolled = page_pixels(ui)
        assert top != scrolled
        panel_action(ui, 4)
        saved = wait_for_profile(ui, profile, saved=True)
        assert saved["active"] == 0 and [tab["path"] for tab in saved["tabs"]] == urls
        assert saved["tabs"][0]["scroll"] == 80 and saved["tabs"][49]["title"] == "Article /49"
        assert requests == ["/49", "/0"], requests

    with session_window(env, "--private", "--lazy-restore") as ui:
        ui.expect("Winter on the Nile")
        assert requests == ["/49", "/0"] and json.loads(profile.read_text()) == saved
    print("Saved 50 tabs in order. Private startup ignored the snapshot.")

    with session_window(env, "--lazy-restore") as ui:
        expect_page(ui, 0)
        assert page_pixels(ui) == scrolled
        assert requests == ["/49", "/0", "/0"], requests
        ui.ctrl("Tab")
        deadline = time.monotonic() + 5
        while requests[-1] != "/1" or children(ui.proc.pid):
            if time.monotonic() >= deadline:
                raise TimeoutError("Failed wake did not finish")
            time.sleep(.02)
        ui.ctrl("r")
        expect_page(ui, 1)
        assert requests.count("/1") == 2, requests
        print("Restored the selected page at 80 px with one GET. Retry after HTTP 503 passed.")

        ctrl_shift(ui, "m")
        ui.ctrl("Tab")
        expect_page(ui, 2)
        ui.keys("-k", "Tab", "draft")
        ui.ctrl("Tab")
        expect_page(ui, 3)
        ctrl_shift(ui, "s")
        ctrl_shift(ui, "Tab")
        ui.expect("draft")
        ctrl_shift(ui, "Tab")
        expect_page(ui, 1)
        ctrl_shift(ui, "Tab")
        expect_page(ui, 0)
        assert page_pixels(ui) == scrolled
        assert requests == ["/49", "/0", "/0", "/1", "/1", "/2", "/3", "/0"], requests
        panel_action(ui, 5)
        wait_for_profile(ui, profile, saved=False)
    print("Protected tab and draft survived. Only the eligible page reloaded. Saved list removed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, display(Path(tmp)) as env, \
            ThreadingHTTPServer(("127.0.0.1", 0), Articles) as server:
        env["XDG_DATA_HOME"] = str(Path(tmp) / "data")
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check(env, server)
        finally:
            server.shutdown()
            thread.join()
