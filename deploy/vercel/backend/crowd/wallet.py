"""Off-chain practice account authentication. Never accept a client-supplied message."""
import base64
import secrets
from datetime import timedelta
from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from crowd.config import settings
from crowd.database import get_db
from crowd.models import User, now_utc
from crowd.security import create_access_token

router = APIRouter(prefix="/v1/wallet")
COOKIE = "__Host-crowd-login"
AUD = "crowd-wallet-v1"


class Identity(BaseModel):
    network: Literal["Ethereum", "Solana"]
    address: str = Field(min_length=32, max_length=44)
    chain: int = Field(default=1, ge=1, le=9007199254740991)


class Proof(BaseModel):
    signature: str = Field(min_length=80, max_length=132)


def origin(request: Request):
    value = request.headers.get("origin")
    if value not in {"https://crowd-auctions.vercel.app", "https://crowd-sand.vercel.app"}:
        raise HTTPException(403, "Use the official CROWD site to sign in.")
    return value


@router.post("/challenge")
def challenge(data: Identity, response: Response, site: str = Depends(origin)):
    from eth_utils import to_checksum_address
    import base58
    try:
        if data.network == "Ethereum":
            address = to_checksum_address(data.address)
        else:
            raw = base58.b58decode(data.address)
            address = base58.b58encode(raw).decode()
            if len(raw) != 32 or address != data.address:
                raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid wallet address.") from None

    now = now_utc()
    end = now + timedelta(minutes=5)
    nonce = secrets.token_hex(16)
    chain = data.chain if data.network == "Ethereum" else "solana:mainnet"
    message = (
        f"{site[8:]} wants you to sign in with your {data.network} account:\n{address}\n\n"
        "Sign in to CROWD practice auctions. No transaction or payment.\n\n"
        f"URI: {site}/account\nVersion: 1\nChain ID: {chain}\nNonce: {nonce}\n"
        f"Issued At: {now.isoformat()}\nExpiration Time: {end.isoformat()}"
    )
    ticket = jwt.encode(dict(aud=AUD, exp=end, site=site, nonce=nonce, message=message,
                             address=address, network=data.network), settings.jwt_secret, algorithm="HS256")
    response.set_cookie(COOKIE, ticket, max_age=300, secure=True, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"message": message}


@router.post("/verify")
def verify(data: Proof, request: Request, response: Response, site: str = Depends(origin),
           db: Session = Depends(get_db)):
    from eth_account import Account
    from eth_account.messages import encode_defunct
    from nacl.signing import VerifyKey
    import base58
    invalid = HTTPException(401, "Signature invalid or expired. Please sign in again.")
    try:
        ticket = jwt.decode(request.cookies.get(COOKIE, ""), settings.jwt_secret,
                            algorithms=["HS256"], audience=AUD, options={"require":["exp"]})
        if ticket["site"] != site:
            raise ValueError
        address, message = ticket["address"], ticket["message"]
        if ticket["network"] == "Ethereum":
            if Account.recover_message(encode_defunct(text=message), signature=data.signature) != address:
                raise ValueError
        else:
            VerifyKey(base58.b58decode(address)).verify(message.encode(), base64.b64decode(data.signature, validate=True))
    except Exception:
        raise invalid from None

    db.execute(text("DELETE FROM wallet_nonces WHERE expires < now() - interval '1 hour'"))
    if not db.scalar(text("INSERT INTO wallet_nonces VALUES (:nonce,to_timestamp(:exp)) ON CONFLICT DO NOTHING RETURNING nonce"),
                     {"nonce": ticket["nonce"], "exp":ticket["exp"]}):
        raise invalid
    identity = ticket["network"] + ":" + address
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:identity))"), {"identity":identity})
    user = db.scalar(select(User).where(User.wallet_address == identity))
    if not user:
        user = User(wallet_address=identity, display_name="Buyer "+secrets.token_hex(3),
                    email=secrets.token_hex(20)+"@example.invalid", password_hash="disabled")
        db.add(user)
        db.flush()
    if not user.is_active:
        raise HTTPException(403, "Account unavailable.")
    token = create_access_token(user)
    db.commit()
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": token}
