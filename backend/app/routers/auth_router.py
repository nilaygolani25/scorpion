from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.auth import create_admin_token, require_admin, verify_admin_login

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
async def admin_login(body: LoginRequest):
    if not verify_admin_login(body.username, body.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token = create_admin_token(body.username.strip())
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": body.username.strip(),
        "role": "admin",
    }


@router.get("/me")
async def admin_me(admin=Depends(require_admin)):
    return admin
