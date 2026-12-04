from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.dependencies import check_auth_rate_limit, get_current_user, make_token
from core.db import authenticate_user, create_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


class AuthIn(BaseModel):
    username: str
    password: str


@router.post("/register")
def api_register(body: AuthIn, request: Request):
    check_auth_rate_limit(request)
    try:
        user = create_user(body.username, body.password)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"token": make_token(user), "user": user}


@router.post("/login")
def api_login(body: AuthIn, request: Request):
    check_auth_rate_limit(request)
    user = authenticate_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu.")
    return {"token": make_token(user), "user": user}


@router.get("/me")
def api_me(user: dict = Depends(get_current_user)):
    return {"user": user}