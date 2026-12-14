"""Small-catalog concept search and local-only visual matching."""

import io
import re
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, HTTPException, Query, Request
from PIL import Image, ImageOps
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from crowd.config import settings
from crowd.database import get_db
from crowd.media import local, normalize
from crowd.security import current_user

CONCEPTS = {
    "watch": "wristwatch watches ghadi ghadiyan घड़ी घडी timepiece",
    "bicycle": "bike cycles cycling cycle साइकिल",
    "shoes": "shoe footwear sneakers trainers jute जूते",
    "headphones": "headset earphones audio earbuds हेडफोन",
    "chair": "chairs seating kursi कुर्सी",
    "camera": "dslr photography कैमरा",
    "vinyl": "records record lp",
    "lamp": "lighting light दीपक",
    "bag": "bags handbag बैग",
    "guitar": "guitars गिटार",
    "vintage": "antique retro old purana पुराना",
}
LOOKUP = {word: key for key, values in CONCEPTS.items() for word in values.split()}
STOP = {
        "me",
        "under",
        "below",
        "less",
        "than",
        "max",
        "upto",
        "in",
        "show",
        "for",
        "find",
        "a",
        "an",
        "the",
        "with",
        "buy",
        "looking",
        "i",
        "want",
        "near",
        "to",
        "rs",
        "rupees",
        "ke",
        "se",
        "kam",
        "mein",
        "तक",
        "में",
        "से",
        "कम",
    }


def concepts(text):
    return {
        LOOKUP.get(w, w) for w in re.findall(r"[a-z0-9]+|[ऀ-ॿ]+", text.casefold()) if w not in STOP
    }


def matches(lots, query):
    q = query.casefold().replace(",", "")
    price = re.search(
        r"(?:under|below|less than|max|upto|up to|₹)\s*(?:rs\.?|₹)?\s*(\d{1,9})(k?)\b", q
    )
    if price:
        q = q[: price.start()] + " " + q[price.end() :]
    wanted = concepts(q)
    results = []
    for a in lots:
        if price and (a.current_bid_paise or a.starting_price_paise) > int(price[1]) * (
            100000 if price[2] else 100
        ):
            continue
        terms = concepts(a.title)
        location = concepts(a.city)
        score = (
            4 * len(wanted & terms)
            + 2 * len(wanted & concepts(a.category + " " + a.condition))
            + len(wanted & concepts(a.description[:400]))
        )
        if wanted and not score and not wanted & location:
            continue
        results.append((score + 2 * len(wanted & location), a))
    return [a for _, a in sorted(results, key=lambda pair: -pair[0])][:8]


def signature(image):
    # Compare an 8x8 colour layout and luminance gradients.
    thumb = ImageOps.fit(image.convert("RGB"), (8, 8), method=Image.Resampling.LANCZOS)
    rgb = thumb.tobytes()
    gray = thumb.convert("L").tobytes()
    return tuple(rgb) + tuple(120 if gray[i + 1] > gray[i] else 0 for i in range(63) if i % 8 != 7)


@lru_cache(maxsize=256)
def cover(path, stamp):
    with Image.open(path) as im:
        return signature(im)


def local_path(url):
    if re.fullmatch(r"/practice/[a-zA-Z0-9_-]+\.(?:jpg|webp|png)", url):
        return Path(__file__).parent / "covers" / Path(url).name
    if local() and re.fullmatch(r"/v1/media/photos/[a-f0-9]{32}/[a-f0-9]{64}\.jpg", url):
        return Path(settings.local_photo_dir) / url.split("/")[-2] / Path(url).name


def visual(raw, fmt, items):
    with Image.open(io.BytesIO(normalize(raw, fmt))) as im:
        query = signature(im)
    scored = []
    for item in items:
        path = local_path(item["image_urls"][0]) if item["image_urls"] else None
        if not path:
            continue
        try:
            features = cover(path, path.stat().st_mtime_ns)
        except (OSError, ValueError):
            continue
        distance = sum(abs(x - y) for x, y in zip(query, features, strict=True))
        # Reject weak neighbours rather than filling the strip with unrelated lots.
        if distance <= 30 * len(query):
            scored.append((distance, item))
    return [item for _, item in sorted(scored, key=lambda pair: pair[0])[:6]]


def card(a):
    return {
        "id": a.id,
        "title": a.title,
        "price_paise": a.current_bid_paise or a.starting_price_paise,
        "image_urls": a.image_urls[:1],
        "city": a.city,
    }


def install(router, live):
    @router.get("/search")
    def search(q: str = Query(min_length=1, max_length=120), db: Session = Depends(get_db)):
        return {"items": [card(a) for a in matches(db.scalars(live().limit(500)), q)]}

    @router.post("/visual")
    async def photo_search(
        request: Request, db: Session = Depends(get_db), user=Depends(current_user)
    ):
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 2050000:
            raise HTTPException(413, "Choose an image under 2 MB")
        async with request.form(max_files=1, max_fields=0) as form:
            photo = form.get("file")
            fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}.get(
                getattr(photo, "content_type", None)
            )
            if not fmt:
                raise HTTPException(422, "Choose JPEG, PNG or WebP")
            raw = await photo.read(2000001)
        if len(raw) > 2000000:
            raise HTTPException(413, "Choose an image under 2 MB")
        cards = await run_in_threadpool(lambda: [card(a) for a in db.scalars(live().limit(100))])
        return {"items": await run_in_threadpool(visual, raw, fmt, cards)}
