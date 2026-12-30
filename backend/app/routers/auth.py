from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, text

from app.deps import CurrentUser, DbSession
from app.models import LoginEvent, LoginEventType, User
from app.ratelimit import login_failure_limit, login_rate_limit, register_rate_limit
from app.schemas import AuthConfig, LoginRequest, RegisterRequest, UserOut
from app.security import (
    clear_auth_cookie,
    create_access_token,
    dummy_verify_password,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from app.services.federation import has_enabled_peers
from app.services.settings import (
    cf_analytics_token,
    effective_banner_level,
    effective_banner_message,
    effective_basemap,
    effective_contact_email,
    effective_date_format,
    effective_invite_code,
    effective_login_message,
    effective_map_center_lat,
    effective_map_center_lon,
    effective_map_radius_km,
    effective_site_name,
    effective_time_format,
    effective_time_zone,
    public_page_enabled,
    published_policy_slugs,
    user_directory_visible,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Arbitrary constant naming the "someone is registering" advisory lock.
_REGISTER_LOCK_KEY = 0x0D0C3271


@router.get("/config", response_model=AuthConfig)
def auth_config(db: DbSession) -> AuthConfig:
    """Public: instance-wide, non-sensitive config the login/register pages
    (and, once signed in, the rest of the app) need — sign-up status, contact
    info, and small branding/behavior overrides like the map's start point."""
    bm = effective_basemap(db)
    return AuthConfig(
        registration_enabled=bool(effective_invite_code(db)),
        needs_setup=db.scalar(select(User.id).limit(1)) is None,
        contact_email=effective_contact_email(db) or None,
        site_name=effective_site_name(db) or None,
        public_page=public_page_enabled(db),
        login_message=effective_login_message(db) or None,
        map_center_lat=effective_map_center_lat(db),
        map_center_lon=effective_map_center_lon(db),
        map_radius_km=effective_map_radius_km(db),
        banner_message=effective_banner_message(db) or None,
        banner_level=effective_banner_level(db),
        user_directory_visible=user_directory_visible(db),
        time_format=effective_time_format(db),
        date_format=effective_date_format(db),
        time_zone=effective_time_zone(db),
        basemap_light_url=bm.url_for(dark=False),
        basemap_dark_url=bm.dark_url,
        basemap_attribution=bm.attribution,
        basemap_monochrome=bm.monochrome,
        published_policies=published_policy_slugs(db),
        has_siblings=has_enabled_peers(db),
        cf_analytics_token=cf_analytics_token(db),
    )


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(register_rate_limit)],
)
def register(body: RegisterRequest, request: Request, response: Response, db: DbSession):
    invite_code = effective_invite_code(db)
    # An access code is always required. With none configured, sign-up is closed.
    if not invite_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is closed. Contact the administrator for access.",
        )
    if not body.invite_code or body.invite_code.strip() != invite_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing access code.",
        )

    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    # First account ever created becomes the admin (bootstrap). Registrations
    # are serialized with a transaction-scoped advisory lock so two sign-ups
    # racing on an empty database can't both see "no users yet".
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTER_LOCK_KEY})
    is_first_user = db.scalar(select(func.count()).select_from(User)) == 0
    user = User(
        email=email,
        name=body.name,
        affiliation=body.affiliation,
        position=body.position,
        password_hash=hash_password(body.password),
        is_admin=is_first_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    set_auth_cookie(response, create_access_token(user.id), request)
    # Record the new account for the admin login-history view (#30).
    db.add(LoginEvent(user_id=user.id, event_type=LoginEventType.register))
    db.commit()
    return user


@router.post("/login", response_model=UserOut, dependencies=[Depends(login_rate_limit)])
def login(body: LoginRequest, request: Request, response: Response, db: DbSession):
    email = body.email.lower()
    # Per-account lockout on repeated failures, independent of the client IP.
    login_failure_limit.check(email)
    user = db.scalar(select(User).where(User.email == email))
    # Unknown email burns the same Argon2 time as a wrong password, so response
    # timing can't be used to discover which emails have accounts.
    if not user:
        dummy_verify_password()
        login_failure_limit.record(email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    if not verify_password(body.password, user.password_hash):
        login_failure_limit.record(email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is deactivated"
        )
    login_failure_limit.reset(email)
    set_auth_cookie(response, create_access_token(user.id), request)
    # Record the successful login for the admin login-history view (#30).
    db.add(LoginEvent(user_id=user.id, event_type=LoginEventType.login))
    db.commit()
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    clear_auth_cookie(response)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user
