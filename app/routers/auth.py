from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import CurrentUser, DbSession
from app.models import Role, User
from app.ratelimit import enforce_login_rate_limit, enforce_register_rate_limit
from app.schemas import ChangePasswordIn, LoginIn, ProfileUpdateIn, RegisterIn, TokenOut, UserOut
from app.security import create_access_token, hash_password, verify_password, verify_password_dummy

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_LOGIN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect email or password",
    headers={"WWW-Authenticate": "Bearer"},
)


def _authenticate(db: DbSession, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password_dummy()
        raise INVALID_LOGIN
    if not verify_password(password, user.password_hash):
        raise INVALID_LOGIN
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been suspended")
    return user


@router.post(
    "/register",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_register_rate_limit)],
)
def register(body: RegisterIn, db: DbSession) -> TokenOut:
    if db.scalar(select(User.id).where(User.email == body.email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    # New accounts are always students. Admins are created with the CLI.
    user = User(email=body.email, name=body.name, password_hash=hash_password(body.password), role=Role.student)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user.id), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut, dependencies=[Depends(enforce_login_rate_limit)])
def login(body: LoginIn, db: DbSession) -> TokenOut:
    user = _authenticate(db, body.email, body.password)
    return TokenOut(access_token=create_access_token(user.id), user=UserOut.model_validate(user))


@router.post(
    "/token",
    include_in_schema=True,
    summary="OAuth2 form login (used by the /docs Authorize button)",
    dependencies=[Depends(enforce_login_rate_limit)],
)
def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> dict:
    user = _authenticate(db, form.username, form.password)
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdateIn, user: CurrentUser, db: DbSession) -> User:
    name = body.name.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Name cannot be empty")
    user.name = name
    db.commit()
    db.refresh(user)
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: ChangePasswordIn, user: CurrentUser, db: DbSession) -> Response:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
