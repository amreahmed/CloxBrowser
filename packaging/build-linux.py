"""Build Clox with SDL's native Wayland shared-memory window surfaces."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build"
REVISION = "5df8c828a11f51b591ae2788b594398245549874"
SHA256 = "7172f861f602f0fc683b79df1e6307742aa6376b0e48dcc5a109059545078d17"
CACHE = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "clox" / REVISION


def build_sdl():
    CACHE.mkdir(exist_ok=True, parents=True)
    source = CACHE / f"SDL-{REVISION}"
    if not source.exists():
        url = f"https://codeload.github.com/libsdl-org/SDL/tar.gz/{REVISION}"
        with tempfile.TemporaryDirectory(dir=CACHE) as temp:
            archive = Path(temp) / "sdl.tar.gz"
            with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as out:
                shutil.copyfileobj(response, out)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
                raise RuntimeError("SDL archive checksum mismatch")
            with tarfile.open(archive) as bundle:
                bundle.extractall(temp, filter="data")
            (Path(temp) / source.name).rename(source)
    build = CACHE / "build"
    subprocess.run([
        "cmake", "-S", source, "-B", build, "-DCMAKE_BUILD_TYPE=Release",
        "-DSDL_SHARED=ON", "-DSDL_STATIC=OFF", "-DSDL_TESTS=OFF",
        "-DSDL_WAYLAND=ON", "-DSDL_X11=ON",
    ], check=True)
    config = (build / "include-config-release/build_config/SDL_build_config.h").read_text()
    for driver in ("WAYLAND", "X11"):
        if f"#define SDL_VIDEO_DRIVER_{driver} 1" not in config:
            raise RuntimeError(f"Install SDL's {driver} build dependencies and rerun")
    subprocess.run(["cmake", "--build", build, "--target", "SDL3-shared",
                    "--parallel", str(min(8, os.cpu_count() or 1))], check=True)
    return build, source / "LICENSE.txt"


def main():
    os.chdir(ROOT)
    build, license_file = build_sdl()
    lib = OUTPUT / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    # Stage complete files so a running browser keeps its original mappings.
    with tempfile.TemporaryDirectory(dir=OUTPUT) as stage:
        stage = Path(stage)
        binary = stage / "clox-browser"
        env = dict(os.environ, BLOOD_CPU="generic", LIBRARY_PATH=str(build), LD_RUN_PATH="$ORIGIN/lib")
        subprocess.run(["blood", "--frozen", "build", "clox_desktop.main", "--release",
                        "--opt", "1", "--lto", "off", "-o", binary], check=True, env=env)
        dynamic = subprocess.check_output(["readelf", "-d", binary], text=True)
        if "[$ORIGIN/lib]" not in dynamic:
            subprocess.run(["patchelf", "--set-rpath", "$ORIGIN/lib", binary], check=True)
        for src, name in [
            (build / "libSDL3.so.0", "libSDL3.so.0"),
            (license_file, "SDL-LICENSE.txt"),
            (ROOT / "packaging/LICENSE.aws-lc", "LICENSE.aws-lc"),
            (ROOT / "packaging/NOTICE.aws-lc", "NOTICE.aws-lc"),
        ]:
            shutil.copy(src, stage / name)
            (stage / name).replace(lib / name)
        binary.replace(OUTPUT / binary.name)


if __name__ == "__main__":
    main()
