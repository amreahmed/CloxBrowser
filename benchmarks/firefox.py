"""Run Firefox's built-in Marionette driver against a fresh test profile."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path


class Firefox:
    def __init__(self, binary, profile):
        self.binary = binary
        self.profile = Path(profile).resolve()
        self._socket = None
        self._request_id = 0

    def __enter__(self):
        self.profile.mkdir(parents=True, exist_ok=True)
        if any((self.profile / name).exists() for name in ("prefs.js", "MarionetteActivePort")):
            raise ValueError("Firefox benchmarks require a fresh profile directory")

        # Let Firefox reserve its own loopback port, avoiding a bind/launch race.
        with (self.profile / "user.js").open("a", encoding="utf-8") as prefs:
            prefs.write('\nuser_pref("marionette.port", 0);\n')
            prefs.write('user_pref("browser.shell.checkDefaultBrowser", false);\n')
            prefs.write('user_pref("browser.startup.homepage_override.mstone", "ignore");\n')

        self._process = subprocess.Popen([
            self.binary, "-headless", "-no-remote", "-profile", self.profile,
            "-marionette", "about:blank",
        ], stdout=sys.stderr, env={**os.environ, "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"})
        try:
            port = self._wait_for_port()
            self._socket = socket.create_connection(("127.0.0.1", port), timeout=35)
            self._reader = self._socket.makefile("rb")
            if self._receive().get("marionetteProtocol") != 3:
                raise RuntimeError("Expected Firefox Marionette protocol v3")
            session = self._command("WebDriver:NewSession")
            self.pid = session["capabilities"]["moz:processID"]
            self.version = session["capabilities"]["browserVersion"]
            self._command("Marionette:SetContext", value="chrome")
            return self
        except BaseException:
            self.close()
            raise

    def _wait_for_port(self):
        port_file = self.profile / "MarionetteActivePort"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(f"Firefox exited during startup ({self._process.returncode})")
            with suppress(FileNotFoundError):
                port = port_file.read_text(encoding="ascii").strip()
                if port:
                    return int(port)
            time.sleep(0.05)
        raise TimeoutError("Firefox did not start Marionette within 30 seconds")

    def _receive(self):
        # Marionette frames use a decimal byte count, colon, then UTF-8 JSON.
        digits = bytearray()
        while (byte := self._reader.read(1)) != b":":
            if not byte:
                raise ConnectionError("Firefox closed the Marionette connection")
            if not byte.isdigit() or len(digits) >= 9:
                raise RuntimeError("Invalid Marionette response length")
            digits.extend(byte)
        return json.loads(self._reader.read(int(digits)))

    def _command(self, name, **params):
        self._request_id += 1
        packet = json.dumps([0, self._request_id, name, params]).encode()
        self._socket.sendall(str(len(packet)).encode() + b":" + packet)
        kind, request_id, error, result = self._receive()
        if kind != 1 or request_id != self._request_id:
            raise RuntimeError(f"Unexpected response to {name}")
        if error:
            raise RuntimeError(f"{name}: {error['message']}\n{error.get('stacktrace', '')}")
        return result

    def install(self, directory):
        path = str(Path(directory).resolve())
        return self._command("Addon:Install", path=path, temporary=True)["value"]

    def chrome(self, script, *args):
        return self._command("WebDriver:ExecuteScript", script=script, args=args)["value"]

    def async_chrome(self, script, *args):
        """The last JS argument is Marionette's completion callback."""
        return self._command("WebDriver:ExecuteAsyncScript", script=script, args=args)["value"]

    def selected(self, script, *args):
        # A sidebar click changes Firefox's selection, not WebDriver's original handle.
        return self.in_browser("selected", script, *args)

    def in_browser(self, target, script, *args):
        result = self.async_chrome("""
            const [target, script, args, done] = arguments;
            const browser = target === "selected" ? window.gBrowser.selectedBrowser
                : window.SidebarController.browser.contentDocument
                    ?.getElementById("webext-panels-browser");
            const frame = browser?.browsingContext?.currentWindowGlobal;
            if (!frame || frame.documentURI.spec === "about:blank") return done({value: null});
            frame.getActor("MarionetteCommands").executeScript(script, args, {timeout: 5000})
                .then(value => done({value}), error => done({error: String(error)}));
        """, target, script, args)
        if "error" in result:
            if "Actor 'MarionetteCommands' destroyed" in result["error"]:
                return None  # Firefox replaced the frame during navigation.
            raise RuntimeError(result["error"])
        return result["value"]

    def close(self):
        if self._socket is not None:
            self._socket.settimeout(3)
            with suppress(OSError, RuntimeError, ValueError):
                self._command("Marionette:Quit", flags=["eForceQuit"])
            self._reader.close()
            self._socket.close()
            self._socket = None
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()

    def __exit__(self, *exc):
        self.close()
