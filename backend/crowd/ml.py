from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crowd.models import Auction, AuctionStatus, Bid, Order, OrderStatus, User, now_utc

TOKEN_RE = re.compile(r"[a-z0-9]+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}")
URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)

# Small built-in corpus for category suggestion. This is a transparent baseline that
# can be replaced by a trained model later.
CATEGORY_KEYWORDS: dict[str, set[str]] = {
    "art": {"art", "painting", "canvas", "print", "sculpture", "poster", "vase", "handmade"},
    "collectibles": {"collectible", "vintage", "rare", "coin", "card", "stamp", "antique", "figure", "vinyl"},
    "electronics": {"phone", "laptop", "camera", "headphones", "earbuds", "tablet", "console", "charger"},
    "fashion": {"shoes", "sneakers", "bag", "watchstrap", "jacket", "shirt", "dress", "leather"},
    "home": {"chair", "table", "lamp", "sofa", "decor", "kitchen", "furniture", "bed"},
    "music": {"guitar", "acoustic guitar", "electric guitar", "piano", "drum", "violin", "audio", "record", "speaker", "amp"},
    "sports": {"cricket", "football", "basketball", "bat", "ball", "cycle", "bike", "fitness"},
    "watches": {"watch", "rolex", "omega", "chronograph", "dial", "automatic", "quartz"},
}

CONDITION_MULTIPLIER = {
    "new": 1.10,
    "like_new": 1.00,
    "good": 0.85,
    "fair": 0.70,
    "collectible": 1.05,
}

PROHIBITED_TERMS = {
    "weapon", "gun", "pistol", "ammo", "explosive", "drug", "cocaine", "heroin",
    "steroid", "counterfeit", "replica", "fake id", "passport", "aadhaar", "pan card",
}
SPAM_TERMS = {"whatsapp", "telegram", "call me", "dm me", "bank transfer", "outside crowd", "paytm only"}


def _tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round_price(paise: int) -> int:
    # Round to a friendly INR step for suggestions.
    if paise < 100_000:
        step = 5_000
    elif paise < 1_000_000:
        step = 10_000
    else:
        step = 50_000
    return max(step, int(round(paise / step) * step))


@dataclass
class PriceSuggestion:
    suggested_start_paise: int
    suggested_reserve_paise: int | None
    expected_final_low_paise: int
    expected_final_high_paise: int
    confidence: float
    comparable_count: int
    rationale: list[str]


def suggest_listing_price(
    db: Session,
    *,
    category: str,
    condition: str,
    city: str | None,
    starting_price_paise: int,
    shipping_paise: int = 0,
) -> PriceSuggestion:
    category = category.strip().lower()
    condition = condition.strip().lower()
    city_norm = city.strip().lower() if city else None

    # Comparable sold auctions: ended auctions with a paid/delivered/shipped order.
    sold = (
        select(Auction.category, Auction.condition, Auction.city, Order.total_paise.label("total"))
        .join(Order, Order.auction_id == Auction.id)
        .where(
            Auction.status == AuctionStatus.ENDED,
            Order.status.in_([OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]),
        )
        .subquery()
    )

    rows = db.execute(select(sold.c.category, sold.c.condition, sold.c.city, sold.c.total)).all()
    comps: list[tuple[float, int]] = []
    for row_category, row_condition, row_city, total in rows:
        if row_category != category:
            continue
        weight = 1.0
        if row_condition == condition:
            weight += 0.35
        if city_norm and row_city and row_city.strip().lower() == city_norm:
            weight += 0.25
        comps.append((weight, int(total)))

    rationale: list[str] = []
    if comps:
        comps.sort(key=lambda item: item[0], reverse=True)
        top = comps[:40]
        values = sorted(price for _, price in top)
        mid = len(values) // 2
        median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) // 2
        low = values[max(0, int(len(values) * 0.25) - 1)]
        high = values[min(len(values) - 1, int(len(values) * 0.75))]
        cond_mult = CONDITION_MULTIPLIER.get(condition, 1.0)
        expected = int(median * cond_mult)
        low = int(low * cond_mult)
        high = int(high * cond_mult)
        # Keep suggestion near seller input when data is thin to avoid wild jumps.
        blend = 0.7 if len(top) >= 10 else 0.45 if len(top) >= 4 else 0.25
        expected = int(expected * blend + starting_price_paise * (1 - blend))
        low = int(low * blend + starting_price_paise * 0.9 * (1 - blend))
        high = int(high * blend + starting_price_paise * 1.2 * (1 - blend))
        confidence = _clamp(0.35 + min(len(top), 25) * 0.02 + (0.08 if city_norm else 0), 0.35, 0.9)
        rationale.append(f"Used {len(top)} comparable sold listings in {category}.")
        if city_norm:
            rationale.append("Boosted listings from the same city.")
        rationale.append("Adjusted for item condition and rounded to INR-friendly steps.")
    else:
        # Cold-start fallback: use seller starting price with condition adjustment.
        cond_mult = CONDITION_MULTIPLIER.get(condition, 1.0)
        expected = int(starting_price_paise * cond_mult)
        low = int(expected * 0.85)
        high = int(expected * 1.25)
        confidence = 0.25
        rationale.append("No comparable sold listings found; used your starting price and condition as a baseline.")

    suggested_start = _round_price(max(100, int(low * 0.9)))
    expected_low = _round_price(max(suggested_start, low))
    expected_high = _round_price(max(expected_low, high))
    reserve = _round_price(max(suggested_start, int(expected * 0.95)))
    if reserve <= suggested_start:
        reserve = None
    return PriceSuggestion(
        suggested_start_paise=suggested_start,
        suggested_reserve_paise=reserve,
        expected_final_low_paise=expected_low,
        expected_final_high_paise=expected_high,
        confidence=round(confidence, 2),
        comparable_count=min(len(comps), 40),
        rationale=rationale,
    )


def suggest_listing_category(*, title: str, description: str = "", category_hint: str | None = None) -> dict:
    text = f"{title} {description}".strip().lower()
    counts: Counter[str] = Counter()
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        for keyword in keywords:
            if " " in keyword:
                if keyword in text:
                    score += 2
            elif re.search(rf"\b{re.escape(keyword)}\b", text):
                score += 1
        if category_hint and category_hint.strip().lower() == category:
            score += 1
        counts[category] = score

    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    best_category, best_score = ranked[0]
    total = sum(score for _, score in ranked) or 1
    confidence = _clamp(best_score / total if best_score else 0.0, 0.0, 0.99)
    suggestions = [
        {"category": name, "score": score}
        for name, score in ranked[:3]
        if score > 0
    ]
    if not suggestions:
        suggestions = [{"category": category_hint or "collectibles", "score": 0}]
        best_category = category_hint or "collectibles"
        confidence = 0.1
    return {
        "suggested_category": best_category,
        "confidence": round(confidence, 2),
        "suggestions": suggestions,
    }


def assess_listing_risk(*, title: str, description: str, category: str, image_count: int) -> dict:
    text = f"{title}\n{description}".lower()
    flags: list[dict[str, str]] = []
    score = 0

    def add(code: str, message: str, weight: int):
        nonlocal score
        score += weight
        flags.append({"code": code, "message": message})

    if EMAIL_RE.search(text) or PHONE_RE.search(text):
        add("contact_info", "Listing contains contact details; keep communication on-platform.", 25)
    if URL_RE.search(text):
        add("external_link", "Listing contains an external link.", 15)
    if any(term in text for term in PROHIBITED_TERMS):
        add("prohibited_keyword", "Listing contains a term that may require manual review.", 45)
    if any(term in text for term in SPAM_TERMS):
        add("spam_keyword", "Listing contains off-platform or spam-like language.", 25)

    caps_words = [word for word in re.findall(r"[A-Z]{4,}", title) if word not in {"INR", "LED", "OEM"}]
    if len(caps_words) >= 2:
        add("shouting_title", "Title looks spammy (excessive capitalization).", 10)

    if len(_tokens(description)) < 8:
        add("thin_description", "Description is thin; add condition/details to improve trust.", 10)
    if image_count <= 1:
        add("few_images", "Only one image provided; more images reduce buyer risk.", 5)

    category_suggestion = suggest_listing_category(title=title, description=description, category_hint=category)
    if category_suggestion["suggested_category"] != category.lower() and category_suggestion["confidence"] >= 0.45:
        add("category_mismatch", f"Content looks closer to '{category_suggestion['suggested_category']}'.", 10)

    score = min(100, score)
    if score >= 60:
        level = "high"
        action = "manual_review"
    elif score >= 25:
        level = "medium"
        action = "review_before_publish"
    else:
        level = "low"
        action = "allow"
    return {
        "risk_score": score,
        "risk_level": level,
        "recommended_action": action,
        "flags": flags,
        "category_suggestion": category_suggestion,
    }


def score_bidder_risk(db: Session, *, user: User, auction: Auction) -> dict:
    now = now_utc()
    reasons: list[str] = []
    score = 0

    account_age_minutes = (now - user.created_at).total_seconds() / 60 if user.created_at else 9999
    if account_age_minutes < 30:
        score += 20
        reasons.append("account_new")

    recent_bids_5m = db.scalar(
        select(func.count()).select_from(Bid).where(
            Bid.bidder_id == user.id,
            Bid.created_at >= now - timedelta(minutes=5),
        )
    ) or 0
    if recent_bids_5m >= 8:
        score += 25
        reasons.append("rapid_bidding")
    elif recent_bids_5m >= 4:
        score += 10
        reasons.append("active_bidding")

    self_seller_bids = db.scalar(
        select(func.count()).select_from(Bid).join(Auction, Auction.id == Bid.auction_id).where(Bid.bidder_id == user.id, Auction.seller_id == user.id)
    ) or 0
    if self_seller_bids > 0:
        score += 10
        reasons.append("has_self_seller_history")

    # Unpaid/cancelled orders after wins can indicate non-serious bidding.
    expired_orders = db.scalar(
        select(func.count()).select_from(Order).where(
            Order.buyer_id == user.id,
            Order.status == OrderStatus.CANCELLED,
            Order.created_at >= now - timedelta(days=90),
        )
    ) or 0
    if expired_orders >= 2:
        score += 30
        reasons.append("repeated_unpaid_orders")
    elif expired_orders == 1:
        score += 10
        reasons.append("recent_unpaid_order")

    # Concentration: many bids on same seller in short period.
    same_seller_bids = db.scalar(
        select(func.count()).select_from(Bid).join(Auction, Auction.id == Bid.auction_id).where(
            Bid.bidder_id == user.id,
            Auction.seller_id == auction.seller_id,
            Bid.created_at >= now - timedelta(hours=24),
        )
    ) or 0
    if same_seller_bids >= 10:
        score += 20
        reasons.append("seller_concentration")

    score = min(100, score)
    level = "high" if score >= 60 else "medium" if score >= 25 else "low"
    return {
        "risk_score": score,
        "risk_level": level,
        "reasons": reasons,
        "recommended_action": "manual_review" if level == "high" else "monitor" if level == "medium" else "allow",
    }


# --- Semantic search (lightweight lexical/semantic baseline) ---

SYNONYMS = {
    "phone": {"mobile", "smartphone", "iphone", "android"},
    "mobile": {"phone", "smartphone"},
    "laptop": {"notebook", "computer", "macbook"},
    "camera": {"dslr", "mirrorless", "photography"},
    "headphones": {"earphones", "earbuds", "audio"},
    "earbuds": {"earphones", "headphones", "audio"},
    "watch": {"wristwatch", "smartwatch"},
    "bike": {"bicycle", "cycle"},
    "car": {"vehicle", "automobile"},
    "sofa": {"couch", "settee"},
    "tv": {"television", "monitor"},
}


def _expand_tokens(tokens: list[str]) -> set[str]:
    out = set(tokens)
    for token in tokens:
        out.update(SYNONYMS.get(token, set()))
        # naive singular/plural
        if token.endswith("s") and len(token) > 3:
            out.add(token[:-1])
        else:
            out.add(token + "s")
    return out


def semantic_auction_ids(db: Session, *, query: str, limit: int = 200) -> list:
    """Return candidate auction IDs ranked by simple semantic/lexical relevance.
    Baseline implementation (no external embedding service) so it works offline.
    """
    tokens = [t for t in _tokens(query) if len(t) > 1]
    if not tokens:
        return []
    expanded = _expand_tokens(tokens)
    candidates = db.execute(
        select(Auction.id, Auction.title, Auction.description, Auction.category, Auction.city)
        .where(Auction.visibility == "visible", Auction.status == AuctionStatus.ACTIVE)
        .order_by(Auction.end_at.asc())
        .limit(500)
    ).all()
    scored = []
    for aid, title, desc, category, city in candidates:
        hay = " ".join([title or "", desc or "", category or "", city or ""]).lower()
        hay_tokens = set(_tokens(hay))
        score = 0
        for token in expanded:
            if token in hay_tokens:
                score += 2
            elif token in hay:
                score += 1
        # phrase bonus
        ql = query.strip().lower()
        if ql and ql in hay:
            score += 3
        if score > 0:
            scored.append((score, aid))
    scored.sort(key=lambda x: (-x[0], str(x[1])))
    return [aid for _, aid in scored[:limit]]


def personalized_scores(db: Session, *, user_id) -> dict[str, float]:
    """Return category affinity scores from recent privacy-safe user events."""
    from crowd.models import UserEvent

    since = now_utc() - timedelta(days=90)
    rows = db.execute(
        select(UserEvent.event_type, Auction.category)
        .join(Auction, Auction.id == UserEvent.auction_id)
        .where(UserEvent.user_id == user_id, UserEvent.created_at >= since)
    ).all()
    weights = {"bid": 5.0, "watch_add": 3.0, "detail_view": 1.5, "click": 1.0, "search": 0.5, "impression": 0.1}
    scores: dict[str, float] = {}
    for event_type, category in rows:
        if not category:
            continue
        scores[category] = scores.get(category, 0.0) + weights.get(event_type, 0.2)
    # normalize
    max_score = max(scores.values()) if scores else 1.0
    return {k: v / max_score for k, v in scores.items()}


def score_listing_quality(
    db: Session,
    *,
    category: str,
    condition: str,
    city: str | None,
    title: str,
    description: str,
    image_count: int,
    starting_price_paise: int,
    shipping_paise: int,
    reserve_price_paise: int | None,
    duration_hours: int,
    seller_id=None,
) -> dict:
    score = 50
    reasons: list[str] = []
    tips: list[str] = []

    # Content quality
    title_len = len((title or "").strip())
    desc_words = len(_tokens(description or ""))
    if 20 <= title_len <= 80:
        score += 5
    else:
        tips.append("Use a clear title (20-80 chars) with brand/model/condition.")
    if desc_words >= 30:
        score += 8
        reasons.append("Detailed description")
    elif desc_words >= 12:
        score += 3
    else:
        score -= 8
        tips.append("Add more details (condition, defects, included items, age).")
    if image_count >= 4:
        score += 10
        reasons.append("Strong photo coverage")
    elif image_count >= 2:
        score += 5
    else:
        score -= 8
        tips.append("Add at least 3-5 clear photos from multiple angles.")

    # Pricing vs comps
    suggestion = suggest_listing_price(db, category=category, condition=condition, city=city, starting_price_paise=starting_price_paise, shipping_paise=shipping_paise)
    if suggestion.comparable_count > 0:
        reasons.append(f"Compared against {suggestion.comparable_count} sold listings")
        if starting_price_paise > suggestion.expected_final_high_paise:
            score -= 12
            tips.append("Starting price is above typical sold range; consider lowering to attract bids.")
        elif starting_price_paise <= suggestion.suggested_start_paise:
            score += 6
            reasons.append("Starting price is competitive")
    if reserve_price_paise:
        if suggestion.comparable_count and reserve_price_paise > suggestion.expected_final_high_paise * 1.2:
            score -= 10
            tips.append("Reserve may be too high versus comparable sales.")
        else:
            reasons.append("Reserve price set")
    else:
        score += 3
        reasons.append("No reserve can increase bidder confidence")

    # Duration / shipping
    if 24 <= duration_hours <= 72 * 7:
        score += 4
    if shipping_paise == 0:
        score += 2
        reasons.append("Free shipping can improve conversion")
    elif shipping_paise > starting_price_paise * 0.3:
        score -= 4
        tips.append("Shipping feels high relative to item price.")

    # Seller reputation
    if seller_id:
        delivered = db.scalar(select(func.count()).select_from(Order).where(Order.seller_id == seller_id, Order.status == OrderStatus.DELIVERED)) or 0
        avg = db.scalar(select(func.avg(Order.total_paise)).where(Order.seller_id == seller_id, Order.status.in_([OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED])))
        if delivered >= 5:
            score += 8
            reasons.append("Established delivery history")
        elif delivered >= 1:
            score += 3
        if avg is not None:
            reasons.append("Seller has completed marketplace orders")

    # Category demand (historical sell-through)
    total_ended = db.scalar(select(func.count()).select_from(Auction).where(Auction.category == category.lower(), Auction.status == AuctionStatus.ENDED)) or 0
    sold_ended = db.scalar(select(func.count()).select_from(Order).join(Auction, Auction.id == Order.auction_id).where(Auction.category == category.lower(), Order.status.in_([OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]))) or 0
    sell_through = (sold_ended / total_ended) if total_ended else None
    if sell_through is not None:
        reasons.append(f"Category historical sell-through {round(sell_through*100)}%")
        if sell_through >= 0.6:
            score += 5
        elif sell_through <= 0.2 and total_ended >= 10:
            score -= 5
            tips.append("This category has lower historical sell-through; strong photos and competitive pricing matter.")

    score = max(0, min(100, score))
    label = "strong" if score >= 75 else "good" if score >= 55 else "needs_improvement"
    return {
        "sell_through_score": score,
        "label": label,
        "reasons": reasons[:8],
        "tips": tips[:6],
        "price_suggestion": {
            "suggested_start_paise": suggestion.suggested_start_paise,
            "expected_final_low_paise": suggestion.expected_final_low_paise,
            "expected_final_high_paise": suggestion.expected_final_high_paise,
            "confidence": suggestion.confidence,
        },
        "disclaimer": "Advisory estimate based on historical data and listing quality heuristics.",
    }


def score_payment_completion_risk(db: Session, *, buyer_id, order_total_paise: int) -> dict:
    """Advisory risk score for unpaid-order likelihood. Used for reminders/support only."""
    now = now_utc()
    reasons = []
    score = 0
    buyer = db.get(User, buyer_id)
    if not buyer:
        return {"risk_score": 0, "risk_level": "low", "reasons": [], "recommended_action": "allow"}

    age_days = ((now - buyer.created_at).total_seconds() / 86400) if buyer.created_at else 999
    if age_days < 1:
        score += 20
        reasons.append("new_account")
    elif age_days < 7:
        score += 8
        reasons.append("recent_account")

    unpaid = db.scalar(select(func.count()).select_from(Order).where(Order.buyer_id == buyer_id, Order.status == OrderStatus.CANCELLED, Order.created_at >= now - timedelta(days=180))) or 0
    completed = db.scalar(select(func.count()).select_from(Order).where(Order.buyer_id == buyer_id, Order.status.in_([OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]))) or 0
    if unpaid >= 2:
        score += 35
        reasons.append("repeat_unpaid_orders")
    elif unpaid == 1:
        score += 15
        reasons.append("prior_unpaid_order")
    if completed >= 3:
        score -= 10
        reasons.append("good_completion_history")

    if order_total_paise >= 5000000:
        score += 10
        reasons.append("high_value_order")
    elif order_total_paise >= 1000000:
        score += 5
        reasons.append("moderate_value_order")

    recent_bids = db.scalar(select(func.count()).select_from(Bid).where(Bid.bidder_id == buyer_id, Bid.created_at >= now - timedelta(hours=1))) or 0
    if recent_bids >= 20:
        score += 10
        reasons.append("high_bid_velocity")

    score = max(0, min(100, score))
    level = "high" if score >= 55 else "medium" if score >= 25 else "low"
    action = "priority_reminders" if level == "high" else "normal_reminders" if level == "medium" else "normal"
    return {
        "risk_score": score,
        "risk_level": level,
        "reasons": reasons,
        "recommended_action": action,
        "disclaimer": "Advisory score for reminders/support prioritization only; does not block legitimate checkout.",
    }
