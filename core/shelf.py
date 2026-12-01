"""Turns uploaded photos and videos of a record shelf into a list of records (read by Claude).

Photos are shrunk to Claude's preferred size. Videos are sampled about once a second, skipping
blurry frames and frames that look almost the same as the last one kept.
"""

import io
import os
import tempfile

from core.names import album_matches, norm_artist

MAX_SIDE = 1568          # Claude reads images up to about this size without shrinking them itself
MAX_FRAMES = 40          # per video
SECONDS_BETWEEN = 1.0
PHOTO_TYPES = ["jpg", "jpeg", "png", "webp", "heic", "heif"]
VIDEO_TYPES = ["mov", "mp4", "m4v"]


def _to_jpeg(img) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def photo_to_jpeg(data: bytes) -> bytes:
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()  # iPhone photos
    except ImportError:
        pass
    return _to_jpeg(ImageOps.exif_transpose(Image.open(io.BytesIO(data))))


def video_frames(data: bytes, suffix: str = ".mp4", max_frames: int = MAX_FRAMES) -> list:
    """JPEG bytes of the sharp, different-looking frames of a video."""
    import cv2
    from PIL import Image

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(data)
        path = f.name
    try:
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, int(fps * SECONDS_BETWEEN))
        if total and total / step > max_frames:
            step = total // max_frames
        candidates = []  # (sharpness, small grey thumbnail, frame)
        idx = 0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if idx % step == 0:
                ok, frame = cap.retrieve()
                if ok:
                    grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    sharp = cv2.Laplacian(grey, cv2.CV_64F).var()
                    candidates.append((sharp, cv2.resize(grey, (64, 36)), frame))
            idx += 1
        cap.release()
    finally:
        os.unlink(path)
    if not candidates:
        return []
    sharpness = sorted(c[0] for c in candidates)
    floor = sharpness[len(sharpness) // 4] * 0.5  # drop frames much blurrier than usual
    kept, last = [], None
    for sharp, thumb, frame in candidates:
        if sharp < floor:
            continue
        if last is not None and cv2.absdiff(thumb, last).mean() < 6:
            continue  # nearly the same view as the frame before
        kept.append(_to_jpeg(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))))
        last = thumb
    return kept[:max_frames]


_RANK = {"high": 3, "medium": 2, "low": 1}


def merge(found: list, owned: list = ()) -> list:
    """One row per record (the same record seen in several photos counts once), best reading kept.
    Each row gets "owned": True if it's already in the collection."""
    out = []
    for r in found:
        same = next((o for o in out if norm_artist(o["artist"]) == norm_artist(r["artist"])
                     and album_matches(o["album"], r["album"])), None)
        if same is None:
            out.append(dict(r, seen=1))
            continue
        same["seen"] += 1
        if _RANK[r["confidence"]] > _RANK[same["confidence"]]:
            same.update(artist=r["artist"], album=r["album"], confidence=r["confidence"])
        if r["catno"] and not same["catno"]:
            same["catno"] = r["catno"]
    for row in out:
        row["owned"] = any(norm_artist(o["artist"]) == norm_artist(row["artist"]) and album_matches(o["album"], row["album"])
                           for o in owned)
    return sorted(out, key=lambda r: (r["owned"], r["artist"].lower(), r["album"].lower()))
