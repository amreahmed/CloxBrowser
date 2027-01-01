"""Check local page timers and tab suspension under private headless Sway."""

from pathlib import Path
import subprocess
import tempfile
import time

from desktop import BROWSER, ROOT, display


PAGE = """<p id="ready">Loaded</p>
<p id="count">Ticks 0</p>
<p id="status">Running</p>
<button id="stop">Stop</button>
<button id="start">Restart</button>
<script>
  let ticks = 0;
  let pulse = setInterval(() => {
    ticks = ticks + 1;
    document.querySelector('#count').textContent = 'Ticks ' + ticks;
  }, 100);
  setTimeout(() => {
    document.querySelector('#ready').textContent = document.querySelector('#ready').textContent + '!';
  }, 150);
  document.querySelector('#stop').addEventListener('click', () => {
    clearInterval(pulse);
    document.querySelector('#status').textContent = 'Stopped ' + ticks;
  });
  document.querySelector('#start').addEventListener('click', () => {
    ticks = 0;
    pulse = setInterval(() => { ticks = ticks + 1; }, 300);
    const cancelled = setTimeout(() => {
      document.querySelector('#ready').textContent = 'Cancellation failed';
    }, 600);
    clearTimeout(cancelled);
    setTimeout(() => {
      clearInterval(pulse);
      document.querySelector('#status').textContent = 'Resumed ' + ticks;
    }, 1200);
  });
</script>"""


def check(env, runtime):
    def keys(*args):
        subprocess.run(["wtype", "-s", "50", *args, "-s", "80"],
                       env=env, timeout=5, check=True)

    def page_text():
        keys("-M", "ctrl", "-k", "a", "-k", "c", "-m", "ctrl")
        return subprocess.check_output(["wl-paste", "-n"], env=env, timeout=5, text=True)

    def frames():
        return trace.read_bytes().count(b".attach(wl_buffer")

    def await_frames(target):
        deadline = time.monotonic() + 5
        while frames() < target:
            if app.poll() is not None:
                raise RuntimeError(trace.read_text()[-1200:])
            if time.monotonic() > deadline:
                raise TimeoutError(f"Expected {target} buffer submissions, got {frames()}")
            time.sleep(.05)

    other = runtime / "other.html"
    other.write_text("<p>Other tab</p>")
    timer = runtime / "timer.html"
    timer.write_text(PAGE)
    trace = runtime / "wayland.log"
    with trace.open("w") as log:
        app = subprocess.Popen([BROWSER, other, timer], cwd=ROOT, stderr=log,
                               env=dict(env, WAYLAND_DEBUG="client"))
    try:
        # Verify the event loop wakes to paint without keyboard or mouse input.
        await_frames(1)
        time.sleep(.25)
        await_frames(frames() + 3)
        keys("-k", "Tab", "-k", "Return")
        stopped = page_text()
        lines = stopped.splitlines()
        assert lines[0] == "Loaded!", stopped
        ticks = int(lines[1].removeprefix("Ticks "))
        assert ticks >= 2 and lines[2] == f"Stopped {ticks}", stopped
        idle = frames()
        time.sleep(.6)
        assert frames() == idle, "Page continued submitting frames after Stop"
        assert page_text() == stopped, "Interval kept running after Stop"

        # Restart and leave in one keyboard sequence. Several interval periods
        # pass while hidden, so the overdue timeout should see just one tick.
        switch = ("-M", "ctrl", "-k", "Tab", "-m", "ctrl")
        keys("-k", "Tab", "-k", "Tab", "-k", "Return", *switch)
        time.sleep(1.5)
        assert page_text() == "Other tab"
        keys(*switch)
        resumed = page_text().splitlines()
        assert resumed[0] == "Loaded!" and resumed[2] == "Resumed 1", resumed
        keys("-M", "ctrl", "-k", "w", "-s", "80", "-k", "w", "-m", "ctrl")
        assert app.wait(timeout=4) == 0
        print("Timeout, interval, cancellation, idle frames and tab suspension passed")
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, display(Path(temp)) as env:
        check(env, Path(temp))
