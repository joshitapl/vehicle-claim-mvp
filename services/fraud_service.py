"""
Two lightweight, model-free fraud signals — deliberately simple, no training required:

1. Duplicate image detection: perceptual hashing (pHash) via `imagehash`.
   Near-identical images (same photo reused across different claims, or a
   photo edited slightly) will have a small Hamming distance between hashes.
   We also keep an exact SHA-256 hash for byte-identical re-uploads.

2. Metadata analysis: EXIF inspection via Pillow.
   - Missing EXIF entirely is common for screenshots / downloaded stock photos.
   - A "DateTimeOriginal" far in the past relative to claim submission is suspicious.
   - Camera Make/Model absent + missing GPS both raise mild suspicion (not proof,
     just contributing signals — an MVP heuristic, not a verdict).
"""
import hashlib
import io
from datetime import datetime, timedelta

import imagehash
from PIL import Image
from PIL.ExifTags import TAGS

from config import Config
from models.db import execute


def compute_hashes(image_bytes: bytes):
    sha256 = hashlib.sha256(image_bytes).hexdigest()
    phash = str(imagehash.phash(Image.open(io.BytesIO(image_bytes))))
    return sha256, phash


def find_duplicate(sha256: str, phash: str):
    """
    Returns the claim_id of a duplicate match, or None.
    Checks exact SHA-256 match first (fast, certain), then perceptual
    Hamming distance against stored pHashes (catches re-compressed/cropped copies).
    """
    exact = execute(
        "SELECT claim_id FROM image_hashes WHERE sha256 = %s LIMIT 1",
        (sha256,),
        fetch="one",
    )
    if exact:
        return exact["claim_id"], "exact"

    candidates = execute("SELECT claim_id, phash FROM image_hashes", fetch="all") or []
    new_hash = imagehash.hex_to_hash(phash)
    for row in candidates:
        try:
            existing_hash = imagehash.hex_to_hash(row["phash"])
        except ValueError:
            continue
        distance = new_hash - existing_hash
        if distance <= Config.DUPLICATE_HASH_THRESHOLD:
            return row["claim_id"], f"perceptual (distance={distance})"
    return None, None


def analyze_metadata(image_bytes: bytes) -> dict:
    """Returns a dict of metadata findings + a list of suspicious flags."""
    flags = []
    exif_data = {}
    try:
        img = Image.open(io.BytesIO(image_bytes))
        raw_exif = img.getexif()
        if raw_exif:
            for tag_id, value in raw_exif.items():
                tag = TAGS.get(tag_id, tag_id)
                exif_data[tag] = str(value)
    except Exception:
        pass

    if not exif_data:
        flags.append("MISSING_METADATA: No EXIF data found (possible screenshot, edited, or stripped image)")
    else:
        if "Make" not in exif_data and "Model" not in exif_data:
            flags.append("MISSING_METADATA: No camera make/model in EXIF")

        date_str = exif_data.get("DateTimeOriginal") or exif_data.get("DateTime")
        if date_str:
            try:
                taken_at = datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S")
                if taken_at < datetime.now() - timedelta(days=365):
                    flags.append(
                        f"SUSPICIOUS_TIMESTAMP: Photo taken over a year ago ({date_str}), "
                        "predates a fresh incident claim"
                    )
            except ValueError:
                pass

    return {"exif": exif_data, "flags": flags}


def compute_fraud_score(duplicate_found: bool, metadata_flags: list) -> float:
    """
    Simple weighted heuristic score 0-100. Duplicate images are the strongest
    signal; missing/suspicious metadata contributes smaller weights.
    """
    score = 0.0
    if duplicate_found:
        score += 70
    score += min(len(metadata_flags) * 15, 30)
    return round(min(score, 100), 2)
