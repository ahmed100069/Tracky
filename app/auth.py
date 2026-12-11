import asyncio
import logging
from functools import lru_cache
from typing import Annotated

import httpx
import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, Request, Response, status

from app.config import get_settings

logger = logging.getLogger(__name__)
ASYMMETRIC_ALGORITHMS = {"ES256", "RS256"}


@lru_cache(maxsize=8)
def jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(
        f"{issuer}/.well-known/jwks.json",
        cache_keys=True,
        timeout=5,
    )


def decode_supabase_access_token(token: str, settings) -> dict:
    issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
    algorithm = jwt.get_unverified_header(token).get("alg")
    if algorithm == "HS256":
        signing_key = settings.supabase_jwt_secret
        if not signing_key:
            raise jwt.InvalidKeyError("SUPABASE_JWT_SECRET is required for HS256 tokens")
    elif algorithm in ASYMMETRIC_ALGORITHMS:
        signing_key = jwks_client(issuer).get_signing_key_from_jwt(token).key
    else:
        raise jwt.InvalidAlgorithmError("Unsupported Supabase JWT signing algorithm")
    return jwt.decode(
        token,
        signing_key,
        algorithms=[algorithm],
        audience="authenticated",
        issuer=issuer,
        options={"require": ["exp", "sub"]},
    )


async def current_user(request: Request, response: Response) -> dict:
    token = request.cookies.get("tracky_session")
    if not token:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    settings = get_settings()
    try:
        claims = await asyncio.to_thread(decode_supabase_access_token, token, settings)
    except jwt.ExpiredSignatureError as exc:
        refresh_token = request.cookies.get("tracky_refresh")
        if not refresh_token:
            raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from exc
        try:
            refreshed = await supabase_auth("token?grant_type=refresh_token", {"refresh_token": refresh_token})
            token = refreshed["access_token"]
            claims = await asyncio.to_thread(decode_supabase_access_token, token, settings)
            cookie_options = {
                "httponly": True, "secure": settings.secure_cookies, "samesite": "lax", "path": "/",
            }
            response.set_cookie(
                "tracky_session", token, max_age=int(refreshed.get("expires_in", 3600)), **cookie_options,
            )
            response.set_cookie(
                "tracky_refresh", refreshed.get("refresh_token", refresh_token),
                max_age=60 * 60 * 24 * 30, **cookie_options,
            )
        except (jwt.PyJWTError, KeyError, ValueError) as refresh_error:
            logger.warning("Supabase session refresh failed (%s)", type(refresh_error).__name__)
            raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from refresh_error
    except jwt.PyJWTError as exc:
        logger.warning("Supabase access-token verification failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from exc
    return {"id": claims["sub"], "email": claims.get("email", "")}


CurrentUser = Annotated[dict, Depends(current_user)]


async def supabase_auth(path: str, payload: dict) -> dict:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/{path}",
            headers={"apikey": settings.supabase_anon_key, "Content-Type": "application/json"},
            json=payload,
        )
    if response.is_error:
        try:
            detail = response.json().get("msg") or response.json().get("message") or "Authentication failed"
        except ValueError:
            detail = "Authentication failed"
        raise ValueError(detail)
    return response.json()
