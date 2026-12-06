"""Local visual quality analyzer and perceptual fingerprint extractor."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import imagehash
import numpy as np
from PIL import Image

from backend.image_utils import open_rgb_image

# Load OpenCV Haar cascades once when available (OpenCV 4.x)
def _load_cascade(filename: str):
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "data"):
        return None
    cascade_path = Path(cv2.data.haarcascades) / filename
    if not cascade_path.exists():
        return None
    clf = cv2.CascadeClassifier(str(cascade_path))
    return clf if not clf.empty() else None


_FACE_CASCADE = _load_cascade("haarcascade_frontalface_default.xml")
_EYE_CASCADE = _load_cascade("haarcascade_eye.xml")
_SMILE_CASCADE = _load_cascade("haarcascade_smile.xml")


@dataclass
class PhotoAnalysis:
    phash: str
    dhash: str
    color_hist: list[float]
    metrics: dict[str, Any]


def _clamp01(value: float) -> float:
    return float(max(0.0, min(1.0, value)))


def _compute_sharpness(gray: np.ndarray, face_boxes: list[tuple[int, int, int, int]]) -> tuple[float, float]:
    """Compute normalized sharpness [0, 1] using Laplacian variance + Tenengrad energy.

    If faces are detected, blend global sharpness with face-region sharpness so portraits
    with sharp faces win over background-focused shots.
    """
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    tenengrad = float(np.mean(gx * gx + gy * gy))

    # Smooth log-like saturation mapping suitable for 800px analysis image
    lap_score = lap_var / (lap_var + 220.0)
    ten_score = tenengrad / (tenengrad + 1800.0)
    global_sharpness = 0.60 * lap_score + 0.40 * ten_score

    if not face_boxes:
        return _clamp01(global_sharpness), round(lap_var, 2)

    face_scores: list[float] = []
    for (x, y, w, h) in face_boxes:
        roi = gray[y : y + h, x : x + w]
        if roi.size < 64:
            continue
        f_lap = float(cv2.Laplacian(roi, cv2.CV_64F).var())
        face_scores.append(f_lap / (f_lap + 160.0))

    if face_scores:
        best_face_sharp = max(face_scores)
        blended = 0.45 * global_sharpness + 0.55 * best_face_sharp
        return _clamp01(blended), round(lap_var, 2)

    return _clamp01(global_sharpness), round(lap_var, 2)


def _compute_exposure(gray: np.ndarray) -> tuple[float, dict[str, float]]:
    """Evaluate exposure balance, dynamic range, and highlight/shadow clipping."""
    hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).flatten()
    total = float(hist.sum()) or 1.0
    hist_norm = hist / total

    mean_luma = float(np.mean(gray)) / 255.0
    std_luma = float(np.std(gray)) / 128.0  # ~0.45-0.65 is healthy contrast

    clipped_shadows = float(hist_norm[:8].sum())
    clipped_highlights = float(hist_norm[248:].sum())

    # Ideal mean brightness around 0.44 - 0.58
    brightness_score = max(0.0, 1.0 - abs(mean_luma - 0.50) / 0.45)
    # Healthy contrast score peaking around std_luma ~ 0.48
    contrast_score = min(1.0, std_luma / 0.48) if std_luma < 0.48 else max(0.35, 1.0 - (std_luma - 0.55) * 0.7)
    # Clipping penalty
    clip_penalty = min(0.75, (clipped_shadows + clipped_highlights) * 1.8)

    score = _clamp01(0.45 * brightness_score + 0.35 * contrast_score + 0.20 * (1.0 - clip_penalty))
    details = {
        "mean_brightness": round(mean_luma, 3),
        "contrast": round(min(1.0, std_luma), 3),
        "clipped_shadows": round(clipped_shadows, 4),
        "clipped_highlights": round(clipped_highlights, 4),
    }
    return score, details


def _compute_colorfulness(rgb: np.ndarray) -> float:
    """Hasler & Süsstrunk colorfulness + balanced HSV saturation."""
    r = rgb[:, :, 0].astype(np.float32)
    g = rgb[:, :, 1].astype(np.float32)
    b = rgb[:, :, 2].astype(np.float32)

    rg = np.abs(r - g)
    yb = np.abs(0.5 * (r + g) - b)
    std_root = np.sqrt(np.std(rg) ** 2 + np.std(yb) ** 2)
    mean_root = np.sqrt(np.mean(rg) ** 2 + np.mean(yb) ** 2)
    cf = float(std_root + 0.3 * mean_root)

    # Ideal colorfulness around 35-75; very low = washed out, very extreme = clipped
    if cf <= 55.0:
        cf_score = cf / 55.0
    else:
        cf_score = max(0.55, 1.0 - (cf - 65.0) / 140.0)

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mean_sat = float(np.mean(hsv[:, :, 1])) / 255.0
    sat_score = max(0.0, 1.0 - abs(mean_sat - 0.38) / 0.45)

    return _clamp01(0.65 * cf_score + 0.35 * sat_score)


def _compute_composition(gray: np.ndarray, face_boxes: list[tuple[int, int, int, int]]) -> float:
    """Evaluate rule-of-thirds visual interest alignment and framing balance."""
    h, w = gray.shape
    edges = cv2.Canny(gray, 60, 150).astype(np.float32) / 255.0
    total_energy = float(edges.sum()) + 1e-6

    # Rule-of-thirds power bands (around 1/3 and 2/3 lines)
    y_coords, x_coords = np.ogrid[:h, :w]
    y_norm = y_coords / float(h)
    x_norm = x_coords / float(w)

    thirds_mask = np.exp(-((x_norm - 1 / 3) ** 2) / 0.018) + np.exp(-((x_norm - 2 / 3) ** 2) / 0.018)
    thirds_mask_y = np.exp(-((y_norm - 1 / 3) ** 2) / 0.018) + np.exp(-((y_norm - 2 / 3) ** 2) / 0.018)
    power_map = np.clip((thirds_mask + thirds_mask_y) * 0.5, 0.0, 1.0)

    thirds_alignment = float((edges * power_map).sum() / total_energy)
    thirds_score = _clamp01(thirds_alignment / 0.58)

    # Left/right visual weight balance (avoid severely lopsided accidental tilts)
    left_energy = float(edges[:, : w // 2].sum())
    right_energy = float(edges[:, w // 2 :].sum())
    lr_balance = 1.0 - abs(left_energy - right_energy) / (left_energy + right_energy + 1e-6)

    # Face framing bonus if faces are comfortably inside frame (not cropped at edge)
    face_framing = 0.5
    if face_boxes:
        framing_scores = []
        for (fx, fy, fw, fh) in face_boxes:
            cx = (fx + fw / 2) / w
            cy = (fy + fh / 2) / h
            # Good portrait framing keeps faces near horizontal thirds/center and upper-middle vertically
            margin_ok = 1.0 if (fx > w * 0.03 and fy > h * 0.03 and fx + fw < w * 0.97 and fy + fh < h * 0.97) else 0.45
            pos_score = max(0.3, 1.0 - abs(cy - 0.38) * 1.1) * max(0.4, 1.0 - abs(cx - 0.5) * 0.8)
            framing_scores.append(0.55 * margin_ok + 0.45 * pos_score)
        face_framing = float(np.mean(framing_scores))
        return _clamp01(0.35 * thirds_score + 0.20 * lr_balance + 0.45 * face_framing)

    return _clamp01(0.65 * thirds_score + 0.35 * lr_balance)


def _detect_faces_and_expressions(
    gray: np.ndarray,
) -> tuple[float, list[tuple[int, int, int, int]], dict[str, int]]:
    """Detect faces, open eyes, and smiles.

    Returns (face_quality_score, face_boxes, counts).
    When no faces are found, returns neutral 0.50 so non-portrait travel shots aren't penalized.
    """
    if _FACE_CASCADE is None:
        return 0.50, [], {"face_count": 0, "eyes_open_faces": 0, "smiling_faces": 0}

    h, w = gray.shape
    min_dim = max(28, int(min(h, w) * 0.06))
    faces = _FACE_CASCADE.detectMultiScale(
        gray,
        scaleFactor=1.15,
        minNeighbors=5,
        minSize=(min_dim, min_dim),
    )

    face_boxes = [(int(x), int(y), int(fw), int(fh)) for (x, y, fw, fh) in faces]
    if not face_boxes:
        return 0.50, [], {"face_count": 0, "eyes_open_faces": 0, "smiling_faces": 0}

    eyes_open_faces = 0
    smiling_faces = 0
    face_scores: list[float] = []

    for (x, y, fw, fh) in face_boxes:
        roi = gray[y : y + fh, x : x + fw]
        upper_roi = roi[: max(1, int(fh * 0.62)), :]
        lower_roi = roi[int(fh * 0.48) :, :]

        eyes = (
            _EYE_CASCADE.detectMultiScale(
                upper_roi,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(max(10, fw // 9), max(10, fh // 9)),
            )
            if _EYE_CASCADE is not None
            else ()
        )
        smiles = (
            _SMILE_CASCADE.detectMultiScale(
                lower_roi,
                scaleFactor=1.35,
                minNeighbors=14,
                minSize=(max(14, fw // 5), max(10, fh // 8)),
            )
            if _SMILE_CASCADE is not None
            else ()
        )

        has_eyes = len(eyes) >= 2
        has_partial_eye = len(eyes) == 1
        has_smile = len(smiles) >= 1

        if has_eyes:
            eyes_open_faces += 1
        if has_smile:
            smiling_faces += 1

        # Score per face: base 0.45 + eyes bonus (up to +0.35) + smile bonus (+0.20)
        f_score = 0.45
        if has_eyes:
            f_score += 0.35
        elif has_partial_eye:
            f_score += 0.16
        if has_smile:
            f_score += 0.20
        face_scores.append(_clamp01(f_score))

    avg_face_score = float(np.mean(face_scores))
    counts = {
        "face_count": len(face_boxes),
        "eyes_open_faces": eyes_open_faces,
        "smiling_faces": smiling_faces,
    }
    return _clamp01(avg_face_score), face_boxes, counts


def _compute_color_histogram(rgb: np.ndarray) -> list[float]:
    """Compute a compact 24-bin normalized HSV histogram for visual similarity matching."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h_hist = cv2.calcHist([hsv], [0], None, [12], [0, 180]).flatten()
    s_hist = cv2.calcHist([hsv], [1], None, [6], [0, 256]).flatten()
    v_hist = cv2.calcHist([hsv], [2], None, [6], [0, 256]).flatten()

    combined = np.concatenate([h_hist, s_hist, v_hist]).astype(np.float32)
    norm = float(np.linalg.norm(combined)) or 1.0
    return [round(float(x / norm), 5) for x in combined]


def analyze_image(path: Path) -> PhotoAnalysis:
    """Run full local visual analysis and perceptual hashing on an image file."""
    pil_img = open_rgb_image(path)

    # Perceptual hashes for fast near-duplicate detection
    phash = str(imagehash.phash(pil_img, hash_size=8))
    dhash = str(imagehash.dhash(pil_img, hash_size=8))

    # Resize to max 800px on longest edge for consistent, fast CV metrics (~25-60ms/image)
    work_img = pil_img.copy()
    work_img.thumbnail((800, 800), Image.Resampling.BILINEAR)
    rgb = np.array(work_img, dtype=np.uint8)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    color_hist = _compute_color_histogram(rgb)
    face_score, face_boxes, face_counts = _detect_faces_and_expressions(gray)
    sharpness_score, laplacian_raw = _compute_sharpness(gray, face_boxes)
    exposure_score, exposure_details = _compute_exposure(gray)
    color_score = _compute_colorfulness(rgb)
    composition_score = _compute_composition(gray, face_boxes)

    metrics = {
        "sharpness": round(sharpness_score, 4),
        "exposure": round(exposure_score, 4),
        "faces": round(face_score, 4),
        "composition": round(composition_score, 4),
        "color": round(color_score, 4),
        "laplacian_var": laplacian_raw,
        **face_counts,
        **exposure_details,
    }

    return PhotoAnalysis(
        phash=phash,
        dhash=dhash,
        color_hist=color_hist,
        metrics=metrics,
    )
