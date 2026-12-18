"""Build notecraft.cloud: the static site plus the browser demo compiled from the pinned desktop source.

The same script runs in CI (.github/workflows/website-pipeline.yml) and on a developer machine
(Windows, Linux or WSL), so a local build is the CI build.

    python scripts/build.py                 # full build into .build/website
    python scripts/build.py --host-tests    # also run the browser host tests (cargo test -p notecraft-web)
    python -m http.server -d .build/website 8080   # then open http://127.0.0.1:8080/demo/

Steps:
  1. Check out notecraft at the commit in desktop.lock into .build/desktop (a clean tree each time;
     the ignored target/ and .notecraft-assets/ folders are kept, so rebuilds are incremental).
  2. Replace that checkout's assets.lock with ours and run `cargo xtask assets-fetch`.
  3. Apply .github/web-build/web.diff (apply-web-diff.py, never `git apply`, which truncates two of its
     files) and patches.yaml.
  4. trunk build --release, wasm-opt, refresh the SRI hash, bundle the Welcome notebook, copy the OCR
     models and ATTRIBUTION.md, check the WASM embeds the desktop version.
  5. Copy site/ around the demo.

Desktop commits from before the assets move (0.0.38 and earlier) have no assets.lock: their fonts,
translations and OCR models are in the desktop tree. For those the build uses the desktop's own
assets and its own .github/web-build recipe, which is exactly what the desktop nightly built, and
records the desktop commit as assets_sha.

Needs: git, Rust (the desktop's rust-toolchain.toml decides the version) with wasm32-unknown-unknown,
trunk 0.22.0, Python 3.11+ with PyYAML. wasm-opt is used from PATH, or binaryen version_133 is
downloaded once into .build/tools.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_BUILD = ROOT / ".github" / "web-build"
DESKTOP_REPO = "https://github.com/AlienTechSoftware/notecraft.git"
BINARYEN = "version_133"
WASM_FEATURES = [
    "--enable-bulk-memory", "--enable-bulk-memory-opt", "--enable-call-indirect-overlong",
    "--enable-multivalue", "--enable-mutable-globals", "--enable-nontrapping-float-to-int",
    "--enable-reference-types", "--enable-sign-ext", "--enable-simd",
]


def pin(name: str) -> str:
    """The first line of a lock file that is not a comment: a full commit hash."""
    for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            if len(line) != 40 or any(c not in "0123456789abcdef" for c in line):
                sys.exit(f"{name}: expected a 40-character commit hash, found {line!r}")
            return line
    sys.exit(f"{name}: no commit hash")


def run(*args: object, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    command = [str(a) for a in args]
    print("+", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=cwd, env=env)
    if result.returncode != 0:
        sys.exit(f"failed ({result.returncode}): {' '.join(command)}")


def output(*args: object, cwd: Path | None = None) -> str:
    return subprocess.run([str(a) for a in args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def checkout_desktop(desktop: Path, sha: str) -> None:
    if not (desktop / ".git").is_dir():
        desktop.mkdir(parents=True, exist_ok=True)
        run("git", "init", "--quiet", desktop)
        run("git", "-C", desktop, "remote", "add", "origin", DESKTOP_REPO)
    # Fetch only the pinned commit; a pin that is not on GitHub fails here.
    run("git", "-C", desktop, "fetch", "--quiet", "--depth=1", "origin", sha)
    run("git", "-C", desktop, "checkout", "--quiet", "--force", "--detach", sha)
    # The patches add and edit files: start from the pinned tree every time. Ignored build output stays.
    run("git", "-C", desktop, "clean", "-fdq")
    head = output("git", "-C", desktop, "rev-parse", "HEAD")
    if head != sha:
        sys.exit(f"desktop checkout is at {head}, expected {sha}")


def wasm_opt(tools: Path) -> str:
    found = shutil.which("wasm-opt")
    if found:
        return found
    system = {"Windows": "x86_64-windows", "Linux": "x86_64-linux", "Darwin": "arm64-macos"}[platform.system()]
    folder = tools / f"binaryen-{BINARYEN}"
    exe = folder / "bin" / ("wasm-opt.exe" if platform.system() == "Windows" else "wasm-opt")
    if not exe.is_file():
        tools.mkdir(parents=True, exist_ok=True)
        archive = tools / f"binaryen-{BINARYEN}.tar.gz"
        url = f"https://github.com/WebAssembly/binaryen/releases/download/{BINARYEN}/binaryen-{BINARYEN}-{system}.tar.gz"
        print(f"downloading {url}", flush=True)
        urllib.request.urlretrieve(url, archive)
        with tarfile.open(archive) as bundle:
            bundle.extractall(tools, filter="data")
    return str(exe)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, default=ROOT / ".build", help="working folder (default .build)")
    parser.add_argument("--host-tests", action="store_true", help="run cargo test -p notecraft-web after patching")
    parser.add_argument("--checkout-only", action="store_true", help="only check out the pinned desktop commit (CI restores its cache next)")
    parser.add_argument("--opt-level", default="-O3", help="wasm-opt level (CI uses -O3; -O1 is much faster locally)")
    args = parser.parse_args()

    work = args.work.resolve()
    desktop = work / "desktop"
    out = work / "website"
    demo = out / "demo"
    desktop_sha, assets_sha = pin("desktop.lock"), pin("assets.lock")
    print(f"desktop {desktop_sha}\nassets  {assets_sha}", flush=True)

    checkout_desktop(desktop, desktop_sha)
    if args.checkout_only:
        return

    env = dict(os.environ)
    env.pop("NOTECRAFT_ASSETS", None)
    env.pop("NOTECRAFT_ASSETS_NO_PIN", None)
    # The desktop's rust-toolchain.toml picks the Rust version, so the target is added from there.
    run("rustup", "target", "add", "wasm32-unknown-unknown", cwd=desktop, env=env)

    lock = desktop / "assets.lock"
    in_tree = not lock.is_file()
    if in_tree:
        # Before the assets move: the desktop commit carries its own assets and web recipe.
        print("desktop commit has no assets.lock: using its own assets and .github/web-build", flush=True)
        recipe = work / "recipe"
        if recipe.exists():
            shutil.rmtree(recipe)
        shutil.copytree(desktop / ".github" / "web-build", recipe)
        ocr = desktop / "assets" / "models" / "ocr"
        assets_sha = desktop_sha
    else:
        # Our assets pin replaces the desktop's, so the website picks its own notecraft-assets commit.
        recipe = WEB_BUILD
        lock.write_text(
            "# Written by notecraft-website scripts/build.py from its own assets.lock.\n" + assets_sha + "\n",
            encoding="utf-8",
        )
        run("cargo", "xtask", "assets-fetch", cwd=desktop, env=env)
        assets = desktop / ".notecraft-assets"
        fetched = output("git", "-C", assets, "rev-parse", "HEAD")
        if fetched != assets_sha:
            sys.exit(f"assets checkout is at {fetched}, expected {assets_sha}")
        ocr = assets / "shared" / "models" / "ocr"

    version = tomllib.loads((desktop / "Cargo.toml").read_text(encoding="utf-8"))["workspace"]["package"]["version"]
    print(f"NoteCraft {version}", flush=True)

    run(sys.executable, recipe / "apply-web-diff.py", desktop, recipe / "web.diff")
    run(sys.executable, recipe / "apply-web-patches.py", desktop, recipe / "patches.yaml")
    if args.host_tests:
        run("cargo", "test", "-p", "notecraft-web", cwd=desktop, env=env)

    # Wasm SIMD: egui's CPU rendering is noticeably faster with it, and every current browser has it.
    config = desktop / ".cargo" / "config.toml"
    config.parent.mkdir(exist_ok=True)
    with config.open("a", encoding="utf-8") as file:
        file.write('\n[target.wasm32-unknown-unknown]\nrustflags = ["-Ctarget-feature=+simd128"]\n')

    if out.exists():
        shutil.rmtree(out)
    run("trunk", "build", "--release", "--dist", demo, "--public-url", "./", cwd=desktop / "apps" / "notecraft-web", env=env)

    optimizer = wasm_opt(work / "tools")
    wasm_files = sorted(demo.glob("*.wasm"))
    if not wasm_files:
        sys.exit("trunk produced no WebAssembly file")
    for wasm in wasm_files:
        run(optimizer, args.opt_level, "--strip-debug", *WASM_FEATURES, wasm, "-o", wasm)
    # wasm-opt rewrote the .wasm after trunk hashed it, so refresh the SRI hash in index.html.
    run(sys.executable, recipe / "rehash_wasm_integrity.py", demo / "index.html", demo)

    run(sys.executable, recipe / "bundle_demo.py", desktop / "docs" / "demo" / "DemoNotebook",
        demo / "welcome-notebook.zip", "--version", version)

    # The OCR models the browser reads from models/ocr (CC BY-SA 4.0; see ATTRIBUTION.md).
    models = demo / "models" / "ocr"
    models.mkdir(parents=True)
    for source in [*sorted(ocr.glob("*.onnx")), ocr / "LICENSE-CC-BY-SA-4.0.txt", desktop / "ATTRIBUTION.md"]:
        shutil.copy2(source, models)
    if not list(models.glob("*.onnx")):
        sys.exit(f"no OCR models in {ocr}")

    if not any(version.encode() in wasm.read_bytes() for wasm in wasm_files):
        sys.exit(f"built web demo does not embed workspace version {version}")
    print(f"built demo embeds NoteCraft {version}", flush=True)

    shutil.copytree(ROOT / "site", out, dirs_exist_ok=True)
    (work / "build-info.txt").write_text(f"desktop_sha={desktop_sha}\nassets_sha={assets_sha}\nversion={version}\n", encoding="utf-8")
    print(f"built {out}", flush=True)


if __name__ == "__main__":
    main()
