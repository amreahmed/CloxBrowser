"""Exercise the installed Clox sidebar in Firefox's own extension panel."""

import argparse
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from firefox import Firefox
from memory import sample

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
from native_host import registered


def wait_for(read, condition=bool, seconds=12):
    end = time.monotonic() + seconds
    while True:
        value = read()
        if condition(value):
            return value
        if time.monotonic() >= end:
            raise TimeoutError(f"Timed out, last state: {value}")
        time.sleep(0.05)


def panel(ff, script, *args):
    return ff.in_browser("sidebar", script, *args)


def state(ff):
    return panel(ff, """
        return {
          status: document.querySelector("#status")?.textContent ?? "",
          rows: Array.from(document.querySelectorAll("#tabs li"), row => ({
            title: row.querySelector(".title").textContent,
            reason: row.querySelector(".reason").textContent,
            eligible: !row.querySelector(".sleep").hidden,
            sleeping: row.dataset.sleeping === "true",
            active: row.querySelector(".select").hasAttribute("aria-current"),
          }))
        };
    """)


def ready(ff, total, eligible, sleeping, engine="Blood"):
    def matches(view):
        if not view or view["status"] != f"{engine} ready":
            return False
        rows = view["rows"]
        return (len(rows) == total and sum(r["eligible"] for r in rows) == eligible
                and sum(r["sleeping"] for r in rows) == sleeping)
    return wait_for(lambda: state(ff), matches)


def click(ff, selector):
    if not panel(ff, """
        const button = document.querySelector(arguments[0]);
        if (!button || button.disabled || button.hidden) return false;
        button.click();
        return true;
    """, selector):
        raise AssertionError(f"Unavailable sidebar action: {selector}")


def smoke(binary):
    with TemporaryDirectory() as folder, registered(), Firefox(binary, Path(folder) / "profile") as ff:
        ff.install(ROOT / "prototype")
        ready(ff, 1, 0, 0)
        click(ff, "#demo")
        initial = ready(ff, 5, 2, 0)
        helpers = sample(ff.pid)["helpers"]
        assert len(helpers) == 1
        ff.chrome("window.SidebarController.hide()")
        wait_for(lambda: ff.chrome("return !window.SidebarController.isOpen"))
        ff.async_chrome("""
            const done = arguments[0];
            window.SidebarController.show("tabs_clox_local-sidebar-action").then(() => done(true));
        """)
        ready(ff, 5, 2, 0)
        assert sample(ff.pid)["helpers"] == helpers
        for index in (2, 3):
            click(ff, f"#tabs li:nth-child({index}) .sleep")
            ready(ff, 5, 3 - index, index - 1)
        assert ff.chrome("return Array.from(window.gBrowser.tabs, t => !!t.linkedPanel)") == [
            True, False, False, True, True,
        ]
        start = time.monotonic()
        click(ff, "#tabs li:nth-child(2) .select")
        wait_for(lambda: ff.chrome("""
            const browser = window.gBrowser;
            return browser.selectedTab === browser.tabs[1] && !!browser.selectedTab.linkedPanel
                && !browser.selectedTab.hasAttribute("busy");
        """))
        wait_for(lambda: ff.selected("return document.body?.dataset.page === 'coast'"))
        elapsed = round(1000 * (time.monotonic() - start), 1)
        restored = ready(ff, 5, 0, 1)
        assert restored["rows"][1]["active"]
        return {"firefox": ff.version, "initial": initial, "helperReused": True,
                "sleepConfirmed": 2, "restored": 1, "wakeWithPollingMs": elapsed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("firefox", help="Path to the Firefox executable")
    print(json.dumps(smoke(parser.parse_args().firefox), indent=2))
