# FramePick — Smart Photo Selection & iPhone-to-Mac Sync

A local, privacy-first Mac server + responsive Web App for:
1. **Selecting the best photo from travel/event bursts & near-duplicates** based on your preferences (sharpness, exposure, faces/open eyes/smiles, composition, color) with **online preference learning** that adapts whenever you override a pick.
2. **Syncing photos from iPhone to Mac** over local Wi-Fi (Safari QR upload or 1-tap Apple Shortcut with SHA-256 incremental deduplication), USB cable (`ImageCaptureCore`), Apple Photos Library, or any Mac folder.
3. **Non-destructive organization**: exports kept winners to `data/curated/<Album>/<YYYY-MM-DD>/` (EXIF & full quality intact) and moves unselected duplicates into a reversible `data/archive/<Album>/` folder with 1-click restore.

## Quick Start

```bash
chmod +x start.sh
./start.sh
```

Then open **http://127.0.0.1:8765** on your Mac, or scan the QR code in the **Sync & Import** tab with your iPhone Camera (on the same Wi-Fi network).

## Key Features

- **iPhone → Mac Sync**
  - **Wi-Fi QR Sync**: Scan the QR code on your iPhone to open the mobile uploader in Safari — supports HEIC, JPEG, PNG, and WebP with automatic SHA-256 duplicate skipping.
  - **iOS Shortcuts Automation**: 1-tap Shortcut guide built into the Sync Hub for background batch syncing.
  - **Mac Folder, Apple Photos & USB iPhone**: Pull photos from Finder folders, macOS Photos.app albums, or a USB-connected iPhone via native `ImageCaptureCore`.
- **Smart Same-Frame Grouping & Preference Learning**
  - Combines perceptual hashing (`pHash` + `dHash`), HSV color histograms, and EXIF timestamps to cluster near-duplicate shots taken at the same spot.
  - Scores each photo locally using OpenCV (Laplacian/Tenengrad sharpness with face-region focus weighting, exposure/clipping, face/eye/smile detection, rule-of-thirds composition, and colorfulness).
  - **Learns your taste**: Choose a preset (*Balanced Travel*, *People & Portraits*, *Landscapes*, *Crisp Action*, *Vibrant*) or tune sliders; every manual override updates your learned preference weights via online Bradley-Terry/logistic updates and immediately re-ranks remaining unreviewed bursts.
- **Fast Mac Keyboard Culling**
  - `←` / `→`: Switch photo in burst
  - `↑` / `↓` (or `J` / `K`): Next / Previous group
  - `Enter` / `Space`: Keep selected photo as Best Only & advance
  - `A`: Accept AI recommendation & advance
  - `C`: Toggle Compare Grid vs. Focus Inspect
  - `Z`: Toggle 2× Zoom Loupe

## Development & Tests

```bash
# Run backend & API test suite
uv run pytest

# Run backend in reload mode
uv run uvicorn backend.main:app --host 0.0.0.0 --port 8765 --reload

# Run frontend dev server (with /api proxy)
npm --prefix frontend run dev
```
