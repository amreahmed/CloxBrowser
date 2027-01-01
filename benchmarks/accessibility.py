"""Check AT-SPI and Orca 51 speech logs on a private D-Bus session and headless Sway.

Run with the system Python and PyGObject, Atspi 2.0 bindings, Orca, Sway and wtype.
Set CLOX_ORCA_PREFIX to the usr directory of an unpacked Orca installation if needed.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from desktop import BROWSER, ROOT, display


@contextmanager
def launch(*command, **kwargs):
    process = subprocess.Popen(command, cwd=ROOT, **kwargs)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def reader(log):
    env = dict(os.environ)
    command = "orca"
    # Support an unpacked Orca installation alongside the system AT-SPI.
    if prefix := env.get("CLOX_ORCA_PREFIX"):
        usr = Path(prefix)
        command = usr / "bin/orca"
        version = f"python{sys.version_info.major}.{sys.version_info.minor}"
        env.update(PYTHONPATH=str(usr / "lib" / version / "site-packages"),
                   GI_TYPELIB_PATH=str(usr / "lib/girepository-1.0"),
                   LD_LIBRARY_PATH=str(usr / "lib"), XDG_DATA_DIRS=f"{usr}/share:/usr/share",
                   GSETTINGS_SCHEMA_DIR=str(usr / "share/glib-2.0/schemas"))
    return launch(command, "--debug-file", log, env=env)


def session(runtime):
    # Import AT-SPI only after isolating both sockets from the desktop.
    socket = runtime / os.environ["WAYLAND_DISPLAY"]
    if (os.environ["WLR_BACKENDS"] != "headless" or
            runtime != Path(os.environ["XDG_RUNTIME_DIR"]) or
            socket.resolve().parent != runtime.resolve() or not socket.is_socket() or
            "WAYLAND_SOCKET" in os.environ or
            not os.environ.get("DBUS_SESSION_BUS_ADDRESS")):
        raise RuntimeError("Missing private test session")
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    def wait_for(check, description):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            while GLib.MainContext.default().iteration(False):
                pass
            if result := check():
                return result
            time.sleep(.05)
        raise TimeoutError(description)

    def spoken(phrase):
        expected = f"SPEECH OUTPUT: '{phrase}'"
        wait_for(lambda: log.exists() and expected.encode() in log.read_bytes(), expected)
        print("Orca", phrase, flush=True)

    def children(node):
        for i in range(node.get_child_count()):
            if child := node.get_child_at_index(i):
                yield child

    def focused(node):
        if node.get_state_set().contains(Atspi.StateType.FOCUSED):
            return node
        for child in children(node):
            if target := focused(child):
                return target

    def move(key, role, name):
        def target():
            node = focused(app)
            if not node or node.get_role() != role or node.get_name() != name:
                return None
            if role == Atspi.Role.PAGE_TAB and not node.get_state_set().contains(Atspi.StateType.SELECTED):
                return None
            return node

        subprocess.run(["wtype", "-s", "50", "-k", key, "-s", "80"], check=True, timeout=3)
        node = wait_for(target, f"Expected {name} to have focus after {key}")
        print("AT-SPI", key, node.get_role_name(), name, flush=True)
        return node

    def selected(node, value):
        assert Atspi.Text.get_text(node, 0, -1) == value
        assert Atspi.Text.get_n_selections(node) == 1
        span = Atspi.Text.get_selection(node, 0)
        assert (span.start_offset, span.end_offset) == (0, len(value))
        assert node.get_caret_offset() == len(value)

    log = runtime / "orca.log"
    registry = next(path for path in (Path("/usr/lib/at-spi2-registryd"),
                                      Path("/usr/libexec/at-spi2-registryd")) if path.exists())
    # Keep a keyboard attached between wtype calls. Removing the last keyboard
    # makes Sway withdraw focus from the window before AT-SPI can inspect it.
    with launch(registry), reader(log), launch("wtype", "-s", "55000"):
        spoken("Screen reader on.")
        Atspi.init()
        desktop = Atspi.get_desktop(0)
        with launch(BROWSER, "fixtures/index.html", "fixtures/manifest.html") as browser:
            app = wait_for(lambda: next((a for a in children(desktop) if a.get_process_id() == browser.pid), None),
                           "Clox on AT-SPI")
            document = wait_for(lambda: focused(app), "Initial document focus")
            assert document.get_role() == Atspi.Role.DOCUMENT_WEB
            assert document.get_parent().get_name() == "Ferry (17) — Clox"
            entry = move("Tab", Atspi.Role.ENTRY, "Passenger name")
            selected(entry, "Nadia")
            spoken("Passenger name entry Nadia selected")
            move("F6", Atspi.Role.PAGE_TAB, "Ferry (17)")
            spoken("Ferry (17) page tab")
            move("Left", Atspi.Role.PAGE_TAB, "Field notes")
            spoken("Field notes page tab")
            move("Right", Atspi.Role.PAGE_TAB, "Ferry (17)")
            move("Tab", Atspi.Role.PUSH_BUTTON, "Close Ferry (17)")
            move("Tab", Atspi.Role.PUSH_BUTTON, "New tab")
            move("Tab", Atspi.Role.PUSH_BUTTON, "Reload")
            spoken("Reload button")
            address = move("Tab", Atspi.Role.ENTRY, "Address")
            selected(address, "fixtures/manifest.html")
            spoken("Address entry fixtures/manifest.html selected")
            move("F6", Atspi.Role.ENTRY, "Passenger name")
            move("Tab", Atspi.Role.PUSH_BUTTON, "Board passenger")
            spoken("Board passenger button")
            subprocess.run(["wtype", "-M", "ctrl", "-k", "l", "-m", "ctrl",
                            str(ROOT / "fixtures/booking.html"), "-k", "Return"], check=True, timeout=3)
            wait_for(lambda: any(child.get_name() == "Ferry bookings — Clox" for child in children(app)),
                     "Booking form navigation")
            move("Tab", Atspi.Role.ENTRY, "Passenger name")
            sailing = move("Tab", Atspi.Role.COMBO_BOX, "Departure")
            assert Atspi.Text.get_text(sailing, 0, -1) == "07:30 · First light"
            subprocess.run(["wtype", "-k", "Down"], check=True, timeout=3)
            wait_for(lambda: Atspi.Text.get_text(sailing, 0, -1) == "12:00 · Noon", "New option caption")
            notes = move("Tab", Atspi.Role.TEXT, "Boarding notes")
            assert notes.get_state_set().contains(Atspi.StateType.MULTI_LINE)
            subprocess.run(["wtype", "Board", "-k", "Return", "early"], check=True, timeout=3)
            wait_for(lambda: Atspi.Text.get_text(notes, 0, -1) == "Board\nearly", "Multiline text")
            bike = move("Tab", Atspi.Role.CHECK_BOX, "Bring a bicycle")
            assert not bike.get_state_set().contains(Atspi.StateType.CHECKED)
            subprocess.run(["wtype", "-k", "space"], check=True, timeout=3)
            wait_for(lambda: bike.get_state_set().contains(Atspi.StateType.CHECKED), "Checked bicycle")
            move("Tab", Atspi.Role.PUSH_BUTTON, "Add to local list")
            subprocess.run(["wtype", "-M", "ctrl", "-k", "w", "-s", "100", "-k", "w", "-m", "ctrl"],
                           check=True, timeout=3)
            assert browser.wait(timeout=5) == 0
        Atspi.exit()


def main():
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env:
        env.pop("NO_AT_BRIDGE", None)
        env.update(CLOX_ACCESSIBILITY="1", LC_ALL="C.UTF-8", LANGUAGE="en",
                   XDG_CONFIG_HOME=f"{temp}/config", XDG_CACHE_HOME=f"{temp}/cache",
                   XDG_DATA_HOME=f"{temp}/data", GSETTINGS_BACKEND="memory",
                   XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="sway",
                   SPEECHD_ADDRESS=f"unix_socket:{temp}/speechd.sock", SPEECHD_CMD="/bin/false")
        subprocess.run(["dbus-run-session", "--", sys.executable, "-B", __file__, temp],
                       env=env, check=True, timeout=55)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        session(Path(sys.argv[1]))
    else:
        main()
