# How notecraft-website relates to notecraft and notecraft-assets

## The short version

- This repo owns the website: pages, the browser build recipe, the two pins, and the deploy.
- The browser demo's **code** comes from notecraft at the commit in `desktop.lock`.
- The demo's **shared files** (fonts, OCR models and the rest) come from notecraft-assets at the
  commit in `assets.lock`.
- Neither pin follows a `main` branch. The site changes only when a PR here moves a pin or edits
  `site/`, and production changes only when someone runs **Deploy website**.

## During the transition

Until the owner hands the site over, **two repos can deploy notecraft.cloud**, both to the same
Azure Static Web App:

- **notecraft** still has `website/`, `.github/web-build/` and its website workflows. Its nightly
  and its **Deploy website** workflow deploy the site from the release commit.
- **notecraft-website** (this repo) deploys from `desktop.lock` and `assets.lock` with
  **Deploy website**.

What this means:

- Each repo needs its own copy of the `AZURE_STATIC_WEB_APPS_API_TOKEN` secret.
- A change to the pages or the web build recipe goes in both repos. Otherwise a deploy from the
  other repo puts the old version back.
- The two repos do not share a deploy lock. Run one deploy at a time.
- Both deploys refuse to put an older desktop commit live. A deploy from the desktop repo writes
  `release-identity.json` without `site_sha`. A deploy from here then compares only the desktop
  commit.

```mermaid
flowchart LR
    NC[notecraft<br/>release commit] -->|nightly or Deploy website| D1[notecraft<br/>website/ + web-build]
    NC -->|desktop.lock| WB[notecraft-website<br/>scripts/build.py]
    D1 --> PROD[notecraft.cloud<br/>Azure Static Web App]
    WB -->|Deploy website, by hand| PROD
```

At the handover a desktop PR removes its copy of the site and its website workflows. From then on
everything below is the only path.

## Repositories

| Repository | Owns | Read by this repo |
|---|---|---|
| **notecraft-website** (this repo) | `site/`, `.github/web-build/`, `desktop.lock`, `assets.lock`, build and deploy workflows | — |
| **notecraft** | The app's code, version number, the Welcome notebook (`docs/demo/DemoNotebook`), `ATTRIBUTION.md` | At `desktop.lock` |
| **notecraft-assets** | Fonts, translations, icons, brand, OCR models | At `assets.lock` |

The desktop repo has its own `assets.lock` for its own builds. For the website build,
`scripts/build.py` replaces it with this repo's, so the website decides which assets it ships.

## Who owns what

| Thing | Source of truth | Where it lives |
|---|---|---|
| Site pages, styles, images | notecraft-website | `site/` |
| How the desktop code becomes a browser app | notecraft-website | `.github/web-build/web.diff`, `patches.yaml` |
| Which desktop commit the demo runs | notecraft-website | `desktop.lock` |
| Which assets the demo uses | notecraft-website | `assets.lock` |
| The demo's code and version number | notecraft | `crates/`, `apps/`, `Cargo.toml` at the pinned commit |
| The Welcome notebook in the demo | notecraft | `docs/demo/DemoNotebook` at the pinned commit |
| OCR models served beside the demo | notecraft-assets | `shared/models/ocr/` at the pinned commit |
| What production serves | notecraft.cloud | `/release-identity.json` |

## How the site is built

```mermaid
flowchart LR
    NC[notecraft<br/>commit in desktop.lock] -->|checkout| DK[.build/desktop]
    AS[notecraft-assets<br/>commit in assets.lock] -->|cargo xtask assets-fetch| DK
    WD[.github/web-build<br/>web.diff, patches.yaml] -->|apply| DK
    DK -->|trunk build, wasm-opt| DEMO[demo/: WASM app]
    DK -->|bundle_demo.py| ZIP[demo/welcome-notebook.zip]
    DK -->|copy| OCR[demo/models/ocr]
    SITE[site/] --> OUT[.build/website]
    DEMO --> OUT
    ZIP --> OUT
    OCR --> OUT
```

`scripts/build.py` does all of this, on CI and on a developer machine alike.

## How a change reaches production

```mermaid
sequenceDiagram
    participant NC as notecraft
    participant WS as notecraft-website
    participant PROD as notecraft.cloud
    NC->>NC: a release (or any commit on main) to show on the site
    WS->>WS: PR moves desktop.lock (and fixes patches if needed)
    WS->>WS: PR check builds the whole site from the pins
    WS->>WS: owner reviews and merges
    WS->>PROD: owner runs Deploy website
    PROD-->>WS: live check: commits, WASM and notebook bytes match
```

## The release identity

The deploy writes `release-identity.json` into the site:

```json
{"source_sha": "<notecraft commit>", "version": "<NoteCraft version>",
 "site_sha": "<notecraft-website commit>", "assets_sha": "<notecraft-assets commit>"}
```

Before uploading, the deploy reads the live file and refuses to move backwards: `source_sha` must
equal or be ahead of the live one in notecraft, and `site_sha` must equal or be ahead of the live
one in this repo. Deploys made from notecraft before the split have no `site_sha`; for those only
the desktop commit is compared.
