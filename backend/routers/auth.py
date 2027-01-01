"""
ReturnSense API — Auth Router (OAuth2 password form for Swagger UI + JSON login)
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from backend.auth import authenticate_user, create_access_token, get_current_user
from backend.schemas import LoginRequest, TokenResponse, UserResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/token", response_model=TokenResponse, summary="OAuth2 Password Login (Swagger Authorize)")
def login_oauth2(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(
        access_token=create_access_token(user),
        role=user["role"],
        email=user["email"],
        full_name=user["full_name"],
    )


@router.post("/login", response_model=TokenResponse, summary="JSON Login")
def login_json(body: LoginRequest):
    user = authenticate_user(body.email, body.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    return TokenResponse(
        access_token=create_access_token(user),
        role=user["role"],
        email=user["email"],
        full_name=user["full_name"],
    )


@router.get("/me", response_model=UserResponse, summary="Current Authenticated User")
def me(user: dict = Depends(get_current_user)):
    return UserResponse(**user)
