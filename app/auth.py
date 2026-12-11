from typing import Annotated

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, Response, status

from app.config import get_settings


async def current_user(request: Request, response: Response) -> dict:
    token = request.cookies.get("tracky_session")
    if not token:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
            issuer=f"{settings.supabase_url.rstrip('/')}/auth/v1",
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        refresh_token = request.cookies.get("tracky_refresh")
        if not refresh_token:
            raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from exc
        try:
            refreshed = await supabase_auth("token?grant_type=refresh_token", {"refresh_token": refresh_token})
            token = refreshed["access_token"]
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
                issuer=f"{settings.supabase_url.rstrip('/')}/auth/v1",
                options={"require": ["exp", "sub"]},
            )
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
            raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from refresh_error
    except jwt.PyJWTError as exc:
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
