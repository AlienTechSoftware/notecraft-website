# notecraft-website

The source of [notecraft.cloud](https://notecraft.cloud/): the site's pages and the browser demo of
NoteCraft.

## The short version

- `site/` holds the pages, styles and images.
- The browser demo at `/demo/` is **compiled from the NoteCraft desktop code**
  ([AlienTechSoftware/notecraft](https://github.com/AlienTechSoftware/notecraft)) at the commit in
  `desktop.lock`, with the shared assets
  ([notecraft-assets](https://github.com/AlienTechSoftware/notecraft-assets)) at the commit in
  `assets.lock`.
- `.github/web-build/` turns the desktop code into a browser app: `web.diff` adds the web app crate,
  and `patches.yaml` makes small source edits.
- Every pull request builds the whole site. Deploying to production is a manual step: Actions,
  **Deploy website**.
- **Transition period:** until the owner hands the site over, the desktop repo still has its own
  copy of the site and can deploy it to the same Azure Static Web App. A change to `site/` or
  `.github/web-build/` must also be made there, or a deploy from the desktop repo puts the old
  version back. See [docs/relationship.md](docs/relationship.md#during-the-transition).

How this repo relates to the desktop and assets repos, with diagrams:
[docs/relationship.md](docs/relationship.md).

## Build it on your computer

Needs git, Rust via rustup (the desktop's `rust-toolchain.toml` picks the version), trunk 0.22.0,
and Python 3.11 or later with PyYAML. `wasm-opt` is taken from PATH, or binaryen version_133 is
downloaded once into `.build/tools`.

```sh
python scripts/build.py --host-tests          # CI's build; wasm-opt -O3 can take a long time
python scripts/build.py --opt-level=-O1       # a faster local build
python -m http.server -d .build/website 8080  # then open http://127.0.0.1:8080/demo/
```

The build works in `.build/`: `.build/desktop` is the pinned desktop checkout (reset to the pin on
every run; its `target/` is kept, so rebuilds are faster) and `.build/website` is the built site.

Tests of the build scripts:

```sh
cd .github/web-build
python test_production_verification.py
python test_rehash_wasm_integrity.py
python test_bundle_demo.py       # needs .build/desktop from a build
python test_language_count.py    # needs .build/desktop from a build
```

## Common changes

| You want to | Do this |
|---|---|
| Change a page, style or image | Edit `site/`, open a PR |
| Put a new NoteCraft release on the site | PR that sets `desktop.lock` to the release commit on notecraft `main`; after it merges, run **Deploy website** |
| Use newer shared assets | PR that sets `assets.lock` to a commit on notecraft-assets `main` |
| Fix a web patch that no longer applies | Update `.github/web-build/web.diff` or `patches.yaml` in the same PR as the `desktop.lock` bump |

`web.diff`'s hunk headers are wrong for two of its files, so `apply-web-diff.py` reads the hunks
itself. Do not switch it to `git apply`, which trusts the headers and silently truncates those files.

## Deploying

**Deploy website** (manual) builds `main` and uploads it to the Azure Static Web App behind
notecraft.cloud. It needs the `AZURE_STATIC_WEB_APPS_API_TOKEN` secret. Before uploading it reads
the live `release-identity.json` and refuses a desktop or site commit older than the one in
production; after uploading it checks the live commits, WASM bytes and Welcome notebook bytes.
