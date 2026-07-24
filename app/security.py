from __future__ import annotations

import json
import re
import secrets
import unicodedata
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import abort, current_app, request
from flask_login import current_user
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError

from .extensions import db
from .models import AdminAudit


USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")


def normalize_identifier(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


def is_safe_next_url(target: str | None) -> bool:
    if not target:
        return False
    reference = urlsplit(request.host_url)
    candidate = urlsplit(target)
    return candidate.scheme in ("", reference.scheme) and candidate.netloc in ("", reference.netloc)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(401)
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def save_validated_image(file_storage) -> str:
    if not file_storage or not file_storage.filename:
        raise ValueError("이미지 파일이 없습니다.")

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_storage.stream.seek(0)
    try:
        with Image.open(file_storage.stream) as probe:
            probe.verify()

        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as image:
            image = ImageOps.exif_transpose(image)
            if image.width < 1 or image.height < 1:
                raise ValueError("유효하지 않은 이미지 크기입니다.")
            if image.width > 6000 or image.height > 6000:
                raise ValueError("이미지 해상도가 너무 큽니다.")
            image.thumbnail((1600, 1600))
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            elif image.mode == "L":
                image = image.convert("RGB")

            filename = f"{secrets.token_hex(20)}.jpg"
            destination = upload_dir / filename
            image.save(destination, format="JPEG", quality=88, optimize=True)
            return filename
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("지원되지 않거나 손상된 이미지입니다.") from exc


def delete_uploaded_image(filename: str | None) -> None:
    if not filename:
        return
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    candidate = (upload_dir / filename).resolve()
    if candidate.parent != upload_dir:
        return
    try:
        candidate.unlink(missing_ok=True)
    except OSError:
        current_app.logger.warning("이미지 삭제 실패: %s", candidate)


def write_admin_audit(action: str, target_type: str, target_id: str | int, details: dict | str | None = None) -> None:
    if not current_user.is_authenticated or not current_user.is_admin:
        raise PermissionError("관리자 감사 로그는 관리자만 기록할 수 있습니다.")

    if isinstance(details, dict):
        details_text = json.dumps(details, ensure_ascii=False, separators=(",", ":"))
    else:
        details_text = details or ""

    audit = AdminAudit(
        admin_id=current_user.id,
        action=action[:80],
        target_type=target_type[:40],
        target_id=str(target_id)[:80],
        details=details_text[:1000],
    )
    db.session.add(audit)


def generate_request_token() -> str:
    return secrets.token_urlsafe(32)


def commit_or_rollback() -> None:
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise
