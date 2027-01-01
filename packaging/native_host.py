"""Register the development helper for Firefox, temporarily in tests or persistently via CLI."""

import argparse
import json
import os
import sys
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

HOST = "org.clox.core"
REGISTRY_KEY = rf"Software\Mozilla\NativeMessagingHosts\{HOST}"
DEFAULT_BINARY = Path(__file__).resolve().parents[1] / "build" / (
    "clox-core.exe" if sys.platform == "win32" else "clox-core"
)


def _check_existing(path, manifest):
    current = json.loads(path.read_text(encoding="utf-8"))
    # A user's description may differ, but the executable and allowlist must match.
    if (not isinstance(current, dict) or not isinstance(current.get("description"), str)
            or any(current.get(k) != v for k, v in manifest.items() if k != "description")):
        raise FileExistsError(f"Conflicting Firefox host registration at {path}")


def _remove_manifest(path, identity, data):
    with suppress(FileNotFoundError):
        if os.path.samestat(identity, path.lstat()) and path.read_bytes() == data:
            path.unlink()


def _remove_empty(directory):
    with suppress(OSError):
        directory.rmdir()


def _publish(path, manifest, cleanup):
    if path.exists():
        _check_existing(path, manifest)
        return
    data = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    if not path.parent.exists():
        path.parent.mkdir(parents=True, mode=0o700)
        cleanup.callback(_remove_empty, path.parent)
    # Publish a complete file without ever replacing an existing registration.
    output = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(output.name)
    try:
        with output:
            output.write(data)
        os.link(temp, path)
        cleanup.callback(_remove_manifest, path, temp.stat(), data)
    except FileExistsError:
        _check_existing(path, manifest)
    finally:
        temp.unlink(missing_ok=True)


def _remove_registry(path):
    import winreg

    with suppress(FileNotFoundError):
        access = winreg.KEY_READ | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY, 0, access) as key:
            if winreg.QueryValueEx(key, "") != (str(path), winreg.REG_SZ):
                return
            winreg.DeleteValue(key, "")
            if winreg.QueryInfoKey(key)[:2] == (0, 0):
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, REGISTRY_KEY)


def _register_windows(manifest, cleanup):
    import winreg

    root = winreg.HKEY_CURRENT_USER
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    try:
        key = winreg.OpenKey(root, REGISTRY_KEY, 0, access)
    except FileNotFoundError:
        pass
    else:
        with key as existing:
            location, kind = winreg.QueryValueEx(existing, "")
            if kind != winreg.REG_SZ or not Path(location).is_absolute():
                raise FileExistsError(f"Conflicting Firefox host at HKCU\\{REGISTRY_KEY}")
            path = Path(location)
            _check_existing(path, manifest)
            return path

    path = Path(os.environ["LOCALAPPDATA"]) / "Clox" / "NativeMessagingHosts" / f"{HOST}.json"
    _publish(path, manifest, cleanup)
    with winreg.CreateKeyEx(root, REGISTRY_KEY, 0, access | winreg.KEY_SET_VALUE) as key:
        if winreg.QueryInfoKey(key)[:2] != (0, 0):
            raise FileExistsError(f"Firefox registration changed at HKCU\\{REGISTRY_KEY}")
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(path))
        cleanup.callback(_remove_registry, path)
    return path


@contextmanager
def registered(binary=DEFAULT_BINARY, *, permanent=False):
    """Yield the host manifest path. Roll back only entries created by this call."""
    binary = Path(binary).resolve(strict=True)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise PermissionError(f"Expected an executable helper at {binary}")
    manifest = {
        "name": HOST,
        "description": "Clox tab ranking",
        "path": str(binary),
        "type": "stdio",
        "allowed_extensions": ["tabs@clox.local"],
    }
    with ExitStack() as cleanup:
        if sys.platform == "linux":
            path = Path.home() / ".mozilla" / "native-messaging-hosts" / f"{HOST}.json"
            _publish(path, manifest, cleanup)
        elif sys.platform == "win32":
            path = _register_windows(manifest, cleanup)
        else:
            raise RuntimeError("Clox supports Linux and Windows")
        yield path
        if permanent:
            cleanup.pop_all()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Register Clox for Firefox for the current user.")
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    with registered(parser.parse_args().binary, permanent=True) as path:
        print(f"Registered {HOST} at {path}")
