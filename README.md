# FramePick — Smart Photo Selection & iPhone-to-Mac Sync

**FramePick** is a local, privacy-first Mac server and responsive Web App (for **Mac + iPhone Safari**) built to solve two everyday travel & event photography headaches:

1. **Too many near-duplicate shots of the same frame** — During trips or events, it's common to snap 3–10 shots of the same landmark, meal, or group portrait. FramePick automatically groups near-duplicate bursts, scores each photo locally, **learns your personal taste from your picks**, and helps you keep only the best shot.
2. **Getting photos from iPhone to Mac without friction** — Sync full-resolution photos (including iPhone **HEIC**) directly over local Wi-Fi via QR code or Apple Shortcuts, plug in via USB, pull from macOS **Photos.app**, or import any Mac folder — with automatic **SHA-256 deduplication** so already-synced photos are skipped.

Everything runs **100% locally on your Mac** — no cloud uploads, no subscriptions, and no Xcode signing required to use on your iPhone.

---

## Table of Contents

- [Key Features](#key-features)
- [How It Works (Architecture)](#how-it-works-architecture)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Step-by-Step Usage Guide](#step-by-step-usage-guide)
  - [1. Syncing Photos from iPhone to Mac](#1-syncing-photos-from-iphone-to-mac)
  - [2. Reviewing Bursts & Selecting the Best Shot](#2-reviewing-bursts--selecting-the-best-shot)
  - [3. Customizing Preferences & Adaptive Learning](#3-customizing-preferences--adaptive-learning)
  - [4. Non-Destructive Organization & Reversible Archive](#4-non-destructive-organization--reversible-archive)
- [Keyboard Shortcuts (Mac)](#keyboard-shortcuts-mac)
- [Repository Structure](#repository-structure)
- [Configuration & Storage Layout](#configuration--storage-layout)
- [API Overview](#api-overview)
- [Development & Testing](#development--testing)
- [Troubleshooting](#troubleshooting)

---

## Key Features

- **Multiple iPhone → Mac Sync Methods**
  - **Wi-Fi QR Code Sync**: Scan a QR code with your iPhone Camera to open a mobile-first Safari uploader with native iOS Photos picker support (HEIC, JPEG, PNG, WebP).
  - **1-Tap Apple Shortcuts Sync**: Built-in Shortcut recipe for batch or scheduled syncing straight from iPhone Photos.
  - **Apple Photos.app Import**: Pull originals from macOS Photos albums or recent library items (ideal if iCloud Photos is enabled).
  - **USB Cable Import**: Native macOS `ImageCaptureCore` Swift helper to pull photos from a plugged-in iPhone.
  - **Mac Folder & Drag-and-Drop**: Non-destructively copy and analyze photos from Finder, AirDrop folders, or SD cards.
  - **Incremental Deduplication**: SHA-256 content fingerprinting skips already-synced files automatically.
- **Same-Frame Burst Grouping**
  - Clusters near-duplicate shots taken at the same spot or burst window using perceptual hashes (`pHash` + `dHash`), 24-bin HSV color histograms, and EXIF timestamps.
  - Adjustable visual similarity threshold and burst time window with instant re-grouping.
- **Local Visual Quality Scoring + Preference Learning**
  - Scores every photo locally with OpenCV on 5 normalized metrics:
    - **Sharpness & Focus** (Laplacian variance + Tenengrad gradient energy, weighted toward detected faces)
    - **Exposure & Dynamic Range** (midtone balance, contrast, highlight/shadow clipping penalties)
    - **Faces, Open Eyes & Smiles** (OpenCV face, eye, and smile detection; neutral for non-portrait landscapes)
    - **Composition & Framing** (rule-of-thirds edge saliency, left/right balance, portrait margin check)
    - **Color & Vibrancy** (Hasler–Süsstrunk colorfulness + balanced HSV saturation)
  - **5 Built-in Style Presets**: *Balanced Travel*, *People & Portraits*, *Landscapes & Architecture*, *Crisp Action*, and *Vibrant & Social*.
  - **Adaptive Learning**: Whenever you pick a winner in a duplicate group, online Bradley-Terry/logistic preference updates shift your learned weights toward the qualities you favor and immediately re-rank remaining unreviewed bursts.
- **Non-Destructive File Organization**
  - Kept winners are copied at full original resolution (EXIF intact) into `data/curated/<Album>/<YYYY-MM-DD>/`.
  - Unselected duplicates are moved to a reversible `data/archive/<Album>/` folder with 1-click **Restore** (never permanently deleted unless you explicitly click **Empty Archive**).

---

## How It Works (Architecture)

```text
┌──────────────────────────────────────────────────────────┐
│  Photo Sources                                           │
│  • iPhone Safari (Wi-Fi QR)    • Apple Photos.app (Mac)  │
│  • iPhone Apple Shortcuts      • USB iPhone (Swift ICC)  │
│  • Finder Drag & Drop / Local Mac Folder                 │
└────────────────────────────┬─────────────────────────────┘
                             │ SHA-256 Dedup + EXIF + HEIC
                             ▼
┌──────────────────────────────────────────────────────────┐
│  FastAPI Local Mac Server (backend/)                     │
│  • OpenCV Quality Analyzer (Sharpness/Light/Faces/Color) │
│  • Burst & Same-Frame Grouper (pHash + dHash + HSV + ts) │
│  • Online Pairwise Preference Learner (SQLite)           │
│  • Non-Destructive Organizer (Curated/ & Archive/)       │
└────────────────────────────┬─────────────────────────────┘
                             │ REST API + Web Thumbnails
                             ▼
┌──────────────────────────────────────────────────────────┐
│  Responsive React + Tailwind Web App (frontend/)         │
│  • Mac Culling Studio (Side-by-Side, Loupe, Shortcuts)   │
│  • iPhone Mobile Sync UI (?mode=mobile)                  │
└──────────────────────────────────────────────────────────┘
```

---

## Prerequisites

- **macOS** (Apple Silicon or Intel; macOS 13+ recommended)
- **[uv](https://docs.astral.sh/uv/)** (Python package manager) & Python 3.11+
- **Node.js 18+** & `npm` (for building the React frontend)
- *(Optional)* Xcode Command Line Tools (`swiftc`) for native USB iPhone import (`xcode-select --install`)

---

## Quick Start

1. **Clone the repository**
   ```bash
   git clone git@github.com:chua5683/PictureSelectionTool.git
   cd PictureSelectionTool
   ```

2. **Install Python dependencies**
   ```bash
   uv sync --extra dev
   ```

3. **Start FramePick**
   ```bash
   ./start.sh
   ```
   `start.sh` builds the frontend automatically on first run, starts the server on `0.0.0.0:8765`, and prints both your **Mac URL** and **iPhone LAN URL**:
   ```text
   Mac URL:    http://127.0.0.1:8765
   iPhone URL: http://192.168.x.x:8765  (or scan QR in Sync Hub)
   ```

4. **Try it immediately (optional)**
   Open `http://127.0.0.1:8765` on your Mac and click **Load Sample Travel Bursts** in the top-right of the **Sync & Import** tab to test duplicate grouping, side-by-side comparison, preference learning, and non-destructive archiving with synthetic travel bursts.

---

## Step-by-Step Usage Guide

### 1. Syncing Photos from iPhone to Mac

Create a new trip/event album anytime using the **`+`** button next to the album dropdown in the top navbar (e.g., *Kyoto Autumn 2026*), then choose any import method in the **Sync & Import** tab:

#### Option A: iPhone Wi-Fi Sync via QR Code (Recommended)
1. Ensure your iPhone and Mac are connected to the **same Wi-Fi network**.
2. Point your iPhone Camera at the **QR code** shown in the **Sync & Import** tab and tap the Safari banner.
3. Choose the destination album on your Mac and tap **Select Photos to Sync**.
4. Pick photos from your iPhone Photos library (multi-select supported; HEIC & JPEG originals are preserved).
5. FramePick hashes each file with SHA-256 to skip anything already synced, transfers new photos in batches, and automatically clusters similar frames.

#### Option B: 1-Tap Apple Shortcuts Automation (iPhone Photos → Mac)
Click **Show 1-Tap Apple Shortcuts Automation Setup** inside the **Sync & Import** tab to get your exact LAN endpoint and pairing token:
1. Open the **Shortcuts** app on your iPhone and tap **`+`**.
2. Add **Select Photos** (enable *Select Multiple*) — or **Find Photos** (e.g., *Date Taken is in the last 7 days*).
3. Add **Get Contents of URL**:
   - **URL**: `http://<your-mac-ip>:8765/api/sync/upload`
   - **Method**: `POST`
   - **Request Body**: `Form`
   - **Form Fields**:
     - `trip_id` = `<album id>` (e.g., `1`)
     - `token` = `<your pairing token from Sync Hub>`
     - `device_name` = `iPhone`
     - `source_type` = `shortcut`
     - `files` = *Photos* (magic variable from step 2)
4. Run the shortcut anytime on home Wi-Fi, or attach it to an iOS **Automation** (e.g., when joining home Wi-Fi or plugging into power).

#### Option C: Mac Apple Photos Library (Great with iCloud Photos)
If iCloud Photos already syncs your iPhone to Mac **Photos.app**:
1. In the **Apple Photos Library** card, click **Load Albums**.
2. On first run, macOS will ask *"Terminal wants to control Photos"* — click **Allow** (or grant permission in **System Settings → Privacy & Security → Automation → Terminal → Photos**).
3. Choose an album (or leave blank to pull the most recent library items), set the photo limit, and click **Import from Apple Photos**.

#### Option D: USB Cable Import (Plugged-in iPhone)
1. Connect your iPhone to your Mac via USB-C / Lightning, unlock it, and tap **Trust This Computer** if prompted.
2. In the **USB iPhone Import** card, click **Scan USB** → **Import from Plugged-in iPhone**.

#### Option E: Mac Folder or Drag-and-Drop
- Drag and drop HEIC/JPEG/PNG/WebP files directly onto the **Drop Photos Here** panel, or browse and import any folder (such as `~/Pictures`, AirDrop downloads, or an SD card) via the **Import Mac Folder** card. Source files on disk are never modified.

---

### 2. Reviewing Bursts & Selecting the Best Shot

Switch to the **Select Best** tab:
- **Left Sidebar**: Lists all photo groups with **Similar Sets (bursts)** prioritized at the top. Use filter pills (**All**, **Similar**, **Todo**, **Done**) to focus on unreviewed duplicate sets.
- **Comparison Grid**: Shows every shot from the same frame side-by-side with:
  - **AI Best** badge and overall preference score (`0–100`)
  - **Top pick why** explanations (e.g., *Better sharpness & focus (+22%)*, *Open eyes & smile detected*)
  - 5-factor metric bars (*Sharp*, *Light*, *Faces*, *Frame*, *Color*)
- **Picking the Winner**:
  - Click **Keep Best Only** (or press `Enter`) to keep the winning shot, mark the other duplicates in the set as rejected, and advance to the next unreviewed group.
  - Want to keep **more than one** photo in a group (or reject a single shot)? Use the secondary **`✓` / `✕`** toggle button on any card.
  - Click the maximize icon or press `C` / `Z` to inspect at full resolution with a **2× Zoom Loupe**.
  - Want to accept all recommendations at once? Click **Accept All Best** in the sidebar.

---

### 3. Customizing Preferences & Adaptive Learning

Open the **Preferences** tab to tailor what "best" means to you:
- **Quick Style Presets**: Switch between *Balanced Travel*, *People & Portraits*, *Landscapes & Architecture*, *Crisp Action*, and *Vibrant & Social*.
- **Custom Sliders**: Adjust the base weight of each quality metric and click **Save & Re-rank Bursts** to immediately update recommendations on unreviewed groups.
- **Adaptive Learning**: Every time you choose a winner in a burst group — especially when you override the AI's suggestion — FramePick records the feature differences and updates your **learned weight deltas** automatically. You can view your learned adjustments (e.g., `+4% learned`) or click **Reset Learned** anytime.
- **Same-Frame Grouping Sensitivity**: Adjust the **Visual Similarity Threshold** (`62%–92%`) and **Burst Time Window** (`10s–300s`), then click **Re-group Current Album** (preserving your already-reviewed picks).

---

### 4. Non-Destructive Organization & Reversible Archive

When you're happy with your selections, click **Organize** in the top-right navbar:
1. Review the summary of **Best Kept Photos**, **Duplicates to Archive**, and reclaimable space.
2. Optionally specify a custom Curated destination folder (e.g., `~/Pictures/Curated`), or leave blank to use `data/curated/`.
3. Click **Export Kept Best Photos & Archive Duplicates**:
   - Kept winners are **copied** at original quality with EXIF metadata intact into `Curated/<Album>/<YYYY-MM-DD>/`.
   - Rejected duplicates are **moved** into `Archive/<Album>/`.
4. Use **Open Curated in Finder** / **Open Archive in Finder** directly from the modal.
5. Switch to the **Reversible Archive** tab inside the modal to preview archived duplicates, **Restore** individual photos (or **Restore All**) back into your album with 1 click, or explicitly **Empty Archive** once you're sure you want to reclaim disk space.

---

## Keyboard Shortcuts (Mac)

| Shortcut | Action |
| :--- | :--- |
| `←` / `→` | Switch focused photo inside the current burst |
| `↑` / `↓` (or `J` / `K`) | Move to previous / next photo group |
| `Enter` or `Space` | Keep focused photo as Best Only & advance to next group |
| `A` | Accept AI's recommended best shot & advance |
| `C` | Toggle **Compare Grid** vs. **Inspect** (filmstrip) view |
| `Z` | Toggle **2× Zoom Loupe** |

---

## Repository Structure

```text
PictureSelectionTool/
├── start.sh                             # One-command build & launch script (prints Mac + iPhone URLs)
├── pyproject.toml                       # Python dependencies & pytest config (managed by uv)
├── backend/
│   ├── main.py                          # FastAPI app, CORS, SPA static file serving
│   ├── config.py                        # Paths, LAN IP detection, persistent Wi-Fi pairing token
│   ├── database.py                      # SQLite schema (trips, photos, groups, preferences, sync_log)
│   ├── image_utils.py                   # HEIC/JPEG loading, EXIF extraction, SHA-256, thumbnails
│   ├── analyzer.py                      # OpenCV quality metrics, face/eye/smile detection, pHash/dHash
│   ├── grouper.py                       # Same-frame & burst clustering engine
│   ├── preferences.py                   # Presets, scoring engine, online pairwise preference learner
│   ├── sync_service.py                  # Wi-Fi ingest, folder import, Apple Photos & USB iPhone bridge
│   ├── organizer.py                     # Non-destructive Curated export, Archive move, Restore & Purge
│   ├── routers/
│   │   ├── sync.py                      # /api/sync/* (QR info, upload, dedup, folder, Photos, USB, demo)
│   │   ├── trips.py                     # /api/trips/* (CRUD, regroup, finalize, archive/restore, media)
│   │   ├── groups.py                    # /api/groups/* (list bursts, pick best, toggle status)
│   │   └── preferences.py               # /api/preferences/* (presets, weights, reset learned)
│   └── tools/
│       └── iphone_usb_import.swift      # Native macOS ImageCaptureCore CLI helper (compiled on demand)
├── frontend/                            # React 19 + TypeScript + Vite + Tailwind CSS v4
│   └── src/
│       ├── App.tsx                      # App shell, album selector, Mac/Mobile mode routing
│       ├── api.ts                       # Typed API client & browser-side SHA-256 helper
│       ├── types.ts                     # Shared TypeScript interfaces
│       └── components/
│           ├── SyncHub.tsx              # QR code, iOS Shortcut guide, drag-drop, Folder/Photos/USB
│           ├── MobileUploadView.tsx     # Mobile-first iPhone Safari incremental uploader
│           ├── CullingWorkspace.tsx     # Side-by-side burst studio, metric bars, loupe, hotkeys
│           ├── PreferencesPanel.tsx     # Presets, weight sliders, learned deltas, grouping sensitivity
│           └── OrganizeModal.tsx        # Non-destructive finalize & reversible archive browser
└── tests/
    ├── test_analyzer_and_grouper.py     # Sharpness/exposure scoring & same-frame clustering tests
    ├── test_preferences.py              # Online pairwise preference learning tests
    └── test_api_workflow.py             # End-to-end sync, dedup, cull, finalize & restore API tests
```

---

## Configuration & Storage Layout

All local application data is stored in `data/` (excluded from Git via `.gitignore`):

```text
data/
├── library.db                           # SQLite database (metadata, groups, scores, learned weights)
├── .sync_token                          # Persistent Wi-Fi pairing token for iPhone sync
├── inbox/trip_<id>/                     # Synced full-resolution originals awaiting review
├── curated/<Album>/<YYYY-MM-DD>/        # Exported best-pick winners (EXIF preserved)
├── archive/<Album>/                     # Reversible archive of unselected duplicate shots
└── thumbnails/                          # Generated 480px thumbnails & 1600px JPEG previews
```

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PST_PORT` | `8765` | Port for the local web server |
| `PST_DATA_DIR` | `./data` | Custom root directory for SQLite DB, inbox, curated, and archive folders |

Example:
```bash
PST_PORT=9000 PST_DATA_DIR=~/Pictures/FramePickData ./start.sh
```

---

## API Overview

Interactive Swagger docs are available while the server is running at **`http://127.0.0.1:8765/docs`**.

- `GET /api/sync/info` — Mac LAN URL, pairing token, QR code PNG data URI, iOS Shortcut steps
- `POST /api/sync/check-hashes` — Pre-upload SHA-256 duplicate check for incremental sync
- `POST /api/sync/upload` — Multi-file upload from iPhone Safari, Shortcuts, or Mac browser
- `POST /api/sync/import-folder` — Non-destructive recursive import from a local Mac directory
- `GET /api/sync/apple-photos/albums` & `POST /api/sync/apple-photos/import` — Apple Photos.app integration
- `GET /api/sync/usb/devices` & `POST /api/sync/usb/import` — USB iPhone discovery & import
- `GET /api/groups/trip/{trip_id}` — List burst & single-shot groups with scores and winner explanations
- `POST /api/groups/{group_id}/select-best` — Pick winner, reject duplicates, and update learned preferences
- `GET /api/preferences` & `PUT /api/preferences` — Manage style presets, sliders, and grouping sensitivity
- `POST /api/trips/{trip_id}/finalize` & `POST /api/trips/{trip_id}/restore` — Organize winners and restore archived duplicates

---

## Development & Testing

```bash
# Run all automated backend & API workflow tests
uv run pytest -v

# Run backend with auto-reload
uv run uvicorn backend.main:app --host 0.0.0.0 --port 8765 --reload

# Run frontend Vite dev server (proxies /api -> localhost:8765)
npm --prefix frontend run dev

# Build production frontend bundle
npm --prefix frontend run build
```

---

## Troubleshooting

- **iPhone cannot open the QR code URL**:
  - Verify your iPhone and Mac are on the **same Wi-Fi network** (not a guest network with client isolation).
  - Check **System Settings → Network → Firewall** on macOS and allow incoming connections for Python / Terminal if Firewall is enabled.
  - Make sure you started `./start.sh` from your Mac Terminal so `ipconfig getifaddr en0` detects your Wi-Fi IP rather than `127.0.0.1`.
- **Apple Photos import fails or shows permission error**:
  - Open **System Settings → Privacy & Security → Automation**, find your Terminal app, and enable **Photos**.
  - If you use *Optimize Mac Storage*, keep Photos.app open so originals can download during export.
- **USB iPhone not detected**:
  - Unlock your iPhone and tap **Trust This Computer** when connected via USB.
  - Ensure Xcode Command Line Tools are installed (`xcode-select --install`) so the native `ImageCaptureCore` helper can compile.
- **HEIC photos**:
  - Fully supported out of the box via `pillow-heif` — originals stay `.heic` in `inbox/` and `curated/`, while fast JPEG thumbnails/previews are generated for instant viewing in every browser.
