import os
import re
import uuid
from werkzeug.utils import secure_filename
from config import Config


def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS
    )


def is_valid_image_signature(file_stream) -> bool:
    """Checks magic bytes so a renamed .exe can't slip through a '.jpg' extension check."""
    header = file_stream.read(12)
    file_stream.seek(0)
    signatures = [
        b"\xff\xd8\xff",              # JPEG
        b"\x89PNG\r\n\x1a\n",         # PNG
        b"RIFF",                       # WEBP (starts with RIFF....WEBP)
    ]
    return any(header.startswith(sig) for sig in signatures)


def make_safe_upload_path(original_filename: str) -> tuple:
    """Returns (unique_filename, full_path). Never trusts the client filename directly."""
    ext = secure_filename(original_filename).rsplit(".", 1)[-1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    full_path = os.path.join(Config.UPLOAD_FOLDER, unique_name)
    return unique_name, full_path


_POLICY_RE = re.compile(r"^[A-Za-z0-9\-\/]{3,50}$")
_REG_RE = re.compile(r"^[A-Za-z0-9\- ]{3,20}$")
_NAME_RE = re.compile(r"^[A-Za-z .'\-]{2,150}$")


def validate_claim_form(policy_number, claimant_name, vehicle_reg_number):
    """Whitelist-based validation to prevent injection/garbage input. Returns list of errors."""
    errors = []
    if not policy_number or not _POLICY_RE.match(policy_number):
        errors.append("Invalid policy number")
    if not claimant_name or not _NAME_RE.match(claimant_name):
        errors.append("Invalid claimant name")
    if not vehicle_reg_number or not _REG_RE.match(vehicle_reg_number):
        errors.append("Invalid vehicle registration number")
    return errors
