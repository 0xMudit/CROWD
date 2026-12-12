"""Quarantine uploads, then publish only decoded and reviewed pixels."""

import hashlib
import io
import re
import uuid
from functools import lru_cache
from pathlib import Path, PurePath

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from crowd.config import settings
from crowd.models import User
from crowd.security import current_user

router = APIRouter(prefix="/v1/media", tags=["media"])
MAX_BYTES = 5_000_000
FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}


@lru_cache
def client(service: str):
    return boto3.client(service, region_name=settings.aws_region)


def normalize(raw, expected):
    try:
        if not 0 < len(raw) <= MAX_BYTES:
            raise HTTPException(413, "Photos must be 5 MB or smaller")
        with Image.open(io.BytesIO(raw), formats=[expected]) as image:
            if image.width * image.height > 16000000 or getattr(image, "is_animated", False):
                raise HTTPException(422, "Use a still image under 16 megapixels")
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.thumbnail((1920, 1920))
            clean.info.clear()
            output = io.BytesIO()
            clean.save(output, "JPEG", quality=88)
        pixels = output.getvalue()
        return pixels
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        raise HTTPException(422, "Could not decode image") from None


def local():
    return bool(
        settings.local_photo_dir and settings.app_env == "development" and not settings.media_bucket
    )


def save_photo(raw, expected, owner):
    pixels = normalize(raw, expected)
    folder = Path(settings.local_photo_dir) / owner
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(pixels).hexdigest() + ".jpg"
    temp = folder / uuid.uuid4().hex
    try:
        temp.write_bytes(pixels)
        temp.replace(folder / name)
    finally:
        temp.unlink(missing_ok=True)
    return {"url": f"/v1/media/photos/{owner}/{name}"}


@router.post("/local")
async def local_upload(request: Request, user: User = Depends(current_user)):
    if not local():
        raise HTTPException(404, "Not found")
    require_seller(user)
    length = request.headers.get("content-length", "")
    if not length.isdigit() or int(length) > MAX_BYTES + 65536:
        raise HTTPException(413, "Choose a file of at most 5 MB")
    async with request.form(max_files=1, max_fields=0) as form:
        photo = form.get("file")
        if not photo or not getattr(photo, "filename", None):
            raise HTTPException(422, "Choose one photo")
        expected = FORMATS.get(PurePath(photo.filename).suffix.lower()[1:])
        if not expected or photo.content_type != "image/" + expected.lower():
            raise HTTPException(422, "Choose JPEG, PNG or WebP")
        raw = await photo.read(MAX_BYTES + 1)
        return await run_in_threadpool(save_photo, raw, expected, user.id.hex)


@router.get("/photos/{owner}/{name}")
def photo(owner: str, name: str):
    if (
        not local()
        or not re.fullmatch("[a-f0-9]{32}", owner)
        or not re.fullmatch(r"[a-f0-9]{64}\.jpg", name)
    ):
        raise HTTPException(404, "Photo not found")
    path = Path(settings.local_photo_dir) / owner / name
    if not path.is_file():
        raise HTTPException(404, "Photo not found")
    return FileResponse(
        path, media_type="image/jpeg", headers={"X-Content-Type-Options": "nosniff"}
    )


def enabled():
    return local() or bool(
        settings.media_bucket and re.fullmatch(r"https://[A-Za-z0-9.-]+", settings.media_cdn)
    )


def require_seller(user: User):
    if not enabled():
        raise HTTPException(503, "Media storage not configured")
    if not user.is_seller_verified:
        raise HTTPException(403, "Seller verification required")


class Upload(BaseModel):
    filename: str = Field(min_length=1, max_length=180)
    mime: str
    size: int = Field(gt=0, le=MAX_BYTES)


@router.post("/uploads")
def upload(data: Upload, user: User = Depends(current_user)):
    require_seller(user)
    ext = PurePath(data.filename).suffix.lower()[1:]
    if ext not in FORMATS or data.mime != "image/" + FORMATS[ext].lower():
        raise HTTPException(422, "Choose a JPEG, PNG or WebP image")
    if local():
        return {"local": True}
    key = f"quarantine/{user.id}/{uuid.uuid4().hex}.{ext}"
    form = client("s3").generate_presigned_post(
        Bucket=settings.media_bucket,
        Key=key,
        Fields={"Content-Type": data.mime},
        Conditions=[{"Content-Type": data.mime}, ["content-length-range", data.size, data.size]],
        ExpiresIn=300,
    )
    return {"key": key, **form}


class Completion(BaseModel):
    key: str = Field(max_length=140)


@router.post("/approve")
def approve(data: Completion, user: User = Depends(current_user)):
    require_seller(user)
    if local():
        raise HTTPException(404, "Not found")
    key = data.key
    if not re.fullmatch(rf"quarantine/{user.id}/[a-f0-9]{{32}}\.(jpeg|jpg|png|webp)", key):
        raise HTTPException(422, "Invalid upload reference")
    storage = client("s3")
    source = {"Bucket": settings.media_bucket, "Key": key}
    expected = FORMATS[key.rsplit(".", 1)[1]]
    try:
        info = storage.head_object(**source)
        version = info.get("VersionId")
        if not version or version == "null":
            raise HTTPException(503, "Versioned storage required")
        if info["ContentLength"] > MAX_BYTES or info["ContentType"] != "image/" + expected.lower():
            raise HTTPException(422, "Image metadata mismatch")
        source["VersionId"] = version
        tags = storage.get_object_tagging(**source)["TagSet"]
        verdict = next((x["Value"] for x in tags if x["Key"] == "GuardDutyMalwareScanStatus"), None)
        if not verdict:
            raise HTTPException(409, "Scan pending", headers={"Retry-After": "3"})
        if verdict != "NO_THREATS_FOUND":
            raise HTTPException(422, "Image failed malware check")
        raw = storage.get_object(**source)["Body"].read(MAX_BYTES + 1)
        pixels = normalize(raw, expected)
        result = client("rekognition").detect_moderation_labels(
            Image={"Bytes": pixels}, MinConfidence=60
        )
        if result["ModerationLabels"]:
            raise HTTPException(422, "Image failed content review")
        target = f"approved/{user.id}/{hashlib.sha256(pixels).hexdigest()}.jpg"
        storage.put_object(
            Bucket=settings.media_bucket, Key=target, Body=pixels, ContentType="image/jpeg"
        )
        return {"url": f"{settings.media_cdn}/{target}"}
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "Image review temporarily unavailable") from None
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        raise HTTPException(422, "Could not decode image") from None


def require_approved(urls, user):
    if settings.app_env == "development" and not settings.media_bucket:
        for url in urls:
            if str(url).startswith("https://"):
                continue
            prefix = f"/v1/media/photos/{user.id.hex}/"
            if not local() or not str(url).startswith(prefix):
                raise HTTPException(422, "Choose one of your own photos")
            photo(user.id.hex, str(url)[len(prefix) :])
        return
    require_seller(user)
    for url in urls:
        prefix = f"{settings.media_cdn}/approved/{user.id}/"
        if not str(url).startswith(prefix) or not re.fullmatch(
            r"[a-f0-9]{64}\.jpg", str(url)[len(prefix) :]
        ):
            raise HTTPException(422, "Only your approved images can be published")
        try:
            client("s3").head_object(
                Bucket=settings.media_bucket, Key=str(url)[len(settings.media_cdn) + 1 :]
            )
        except (BotoCoreError, ClientError):
            raise HTTPException(422, "Approved image unavailable") from None
