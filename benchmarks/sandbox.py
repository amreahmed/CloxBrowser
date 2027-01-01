"""Exercise the installed Linux x86-64 renderer without opening a window."""

from contextlib import contextmanager
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys


BROWSER = Path(__file__).resolve().parents[1] / "build/clox-browser"
LIMIT = 8 * 1024 * 1024
EMPTY = {"local": [], "session": []}


def receive(channel, count):
    data = bytearray()
    while len(data) < count:
        part = channel.recv(count - len(data))
        if not part:
            raise EOFError("Renderer closed its channel")
        data.extend(part)
    return data


def frame(channel, value):
    if not isinstance(value, str):
        value = json.dumps(value)
    data = value.encode()
    channel.sendall(struct.pack(">I", len(data)) + data)


def reply(channel):
    size, = struct.unpack(">I", receive(channel, 4))
    assert size <= LIMIT
    return json.loads(receive(channel, size))


@contextmanager
def renderer(binary):
    parent, child = socket.socketpair()
    parent.settimeout(3)
    with parent, child, subprocess.Popen(
        [binary, "--clox-renderer"], env={}, stdin=child
    ) as worker:
        child.close()
        try:
            assert receive(parent, 1) == b"R"
            proc = Path("/proc", str(worker.pid))
            status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
            assert int(status["NoNewPrivs"]) == 1
            assert int(status["Seccomp"]) == 2
            limits = (proc / "limits").read_text().splitlines()
            for name, maximum in (("Max open files", 1), ("Max cpu time", 30),
                                  ("Max address space", 256 * 1024 * 1024)):
                row = next(line for line in limits if line.startswith(name))
                soft, hard = row[len(name):].split()[:2]
                assert int(soft) <= int(hard) <= maximum
            yield parent, worker
        finally:
            parent.close()
            try:
                worker.wait(timeout=3)
            except subprocess.TimeoutExpired:
                worker.kill()
                raise


def render_with_fallback(binary, body, script):
    policy = {"scripts": False, "inline_scripts": False, "script_nonce": "Test1234",
              "eval_strings": False, "data_workers": False}
    fallback = "<noscript><a href='/help'>Help</a></noscript>"
    with renderer(binary) as (channel, worker):
        frame(channel, {"secure": True, "policy": policy})
        frame(channel, f"<body>{fallback}{body}<script nonce='Test1234'>{script}</script></body>")
        assert reply(channel) == []
        frame(channel, {"storage": EMPTY, "bodies": []})
        update = reply(channel)
    assert worker.returncode == 0
    return update


def check(binary):
    # A plain stdin pipe cannot serve as an authenticated browser channel.
    result = subprocess.run([binary, "--clox-renderer"], input=b"", timeout=3)
    assert result.returncode == 1

    html = """<title>Static</title><link rel="stylesheet" href="/site.css">
        <p id="greeting">Hello</p><img src="/site.png" alt="Strip">
        <script src="/site.js"></script>"""
    strip = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+K"
             "AAAAD0lEQVR4nGP4z8DwHwgbABB5A359Y87XAAAAAElFTkSuQmCC")
    script = """document.title = 'مرحبا';
        localStorage.setItem('opened', 'yes');
        setTimeout(() => { document.title = 'Finished'; }, 100);"""
    with renderer(binary) as (channel, worker):
        frame(channel, {"secure": False, "policy": {}})
        frame(channel, html)
        resources = reply(channel)
        assert resources == [{"href": "/site.css", "script": False, "media": False, "image": False},
                             {"href": "/site.js", "script": True, "media": False, "image": False},
                             {"href": "/site.png", "script": False, "media": True, "image": True}]
        frame(channel, {"storage": EMPTY, "bodies": ["p {color: red}", script, strip]})
        update = reply(channel)
        view = update["view_data"]
        assert view["title"] == "مرحبا" and update["deadline"] == 100
        assert update["storage"]["local"] == [{"key": "opened", "value": "yes"}]
        index = next(i for i, node in enumerate(view["nodes"]) if node["id"] == "greeting")
        assert view["styles"][index]["color"] == 0xff0000ff
        picture, = view["media"]
        assert view["nodes"][picture["node"]]["tag"] == "img"
        assert (picture["width"], picture["height"]) == (2, 1)
        frame(channel, {"node": 0, "event": None, "key": "", "elapsed": 100,
                        "submitter": 0, "fields": [], "storage": update["storage"]})
        changed = reply(channel)["view_data"]
        assert changed["title"] == "Finished" and changed["media"] == []
    assert worker.returncode == 0

    with renderer(binary) as (channel, worker):
        frame(channel, "reader")
        frame(channel, html + "<script>document.title='Active';</script>")
        assert reply(channel) == []
        frame(channel, {"storage": EMPTY, "bodies": []})
        update = reply(channel)
        assert update["reader"] and update["view_data"]["title"] == "Static"
        assert update["storage"] == EMPTY
        assert worker.wait(timeout=3) == 0

    for source in (strip, "<script>document.title='Active';</script>"):
        with renderer(binary) as (channel, worker):
            frame(channel, "image")
            frame(channel, source)
            assert reply(channel) == []
            frame(channel, {"storage": EMPTY, "bodies": []})
            update = reply(channel)
            view = update["view_data"]
            assert update["reader"] and update["storage"] == EMPTY and not update["events"]
            assert [node["tag"] for node in view["nodes"]] == ["#document", "body", "img"]
            if source == strip:
                picture, = view["media"]
                assert (picture["node"], picture["width"], picture["height"]) == (2, 2, 1)
            else:
                assert not view["media"] and not view["title"]
            assert worker.wait(timeout=3) == 0

    write = "localStorage.setItem('opened', 'yes');"
    failed = write + " throw 'failed';"
    for body in ("", "<main><div id='app'> </div></main>"):
        update = render_with_fallback(binary, body, failed)
        assert update["reader"] and update["storage"] == EMPTY
        nodes = update["view_data"]["nodes"]
        assert nodes[2]["href"] == "/help" and nodes[3]["text"] == "Help"
    for body in ("<p>Static</p>", "<input>", f"<img src='{strip}'>", "<a href='/' aria-label='Home'></a>"):
        update = render_with_fallback(binary, body, failed)
        assert not update["reader"] and update["storage"] == EMPTY

    update = render_with_fallback(binary, "", "setTimeout(() => { document.title = 'Finished'; }, 100);")
    assert not update["reader"] and update["deadline"] == 100
    assert len(update["view_data"]["nodes"]) == 2
    update = render_with_fallback(binary, "", write)
    assert not update["reader"] and update["storage"]["local"] == [{"key": "opened", "value": "yes"}]

    for invalid in (struct.pack(">I", LIMIT + 1), b"\0\0\0\x01\xff", b"\0\0\0\x06act"):
        with renderer(binary) as (channel, worker):
            channel.sendall(invalid)
            channel.shutdown(socket.SHUT_WR)
            assert worker.wait(timeout=3) == 1


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else BROWSER)
    print("Passed Linux sandbox, active renderer, reader and IPC validation checks.")
