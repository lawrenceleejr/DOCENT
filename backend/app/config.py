from functools import lru_cache

from pydantic_settings import BaseSettings

from app.services import basemap


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://docent:docent@localhost:5432/docent"
    secret_key: str = "dev-secret-do-not-use-in-production"
    # An access code is REQUIRED to register. If this is empty, registration is
    # closed entirely (no one can sign up until an admin sets a code).
    invite_code: str = ""
    # Shown on the login/register pages so people know where to request an access
    # code or a password reset. Empty falls back to a generic message.
    contact_email: str = ""
    # Canonical public address of this instance, e.g. https://docent.your-org.edu.
    # Informational: used to generate the DNS / reverse-proxy setup guide in the
    # admin panel. Admins can set it from the UI (DB value overrides this).
    site_url: str = ""
    # Community name shown in the header, on the login page, and on the public
    # impact page (e.g. "UTK Physics Outreach"). Empty = plain DOCENT branding.
    site_name: str = ""
    # Whether the unauthenticated read-only /impact page is served. Default off;
    # admins can flip it from the UI (DB value overrides this).
    public_page: bool = False
    # Optional free-text announcement shown on the login page (e.g. maintenance
    # notices, a welcome blurb). Empty = nothing shown. Admin-editable from the UI.
    login_message: str = ""
    # Where the Map page centers on first load (defaults to Tennessee, this
    # project's original deployment). Admin-editable from the UI.
    map_center_lat: float = 35.86
    map_center_lon: float = -86.36
    # Rough coverage radius (km) around the map center. Drives the map's
    # initial zoom and the "schools you attended" catalog scope.
    map_radius_km: float = 80.0
    # Optional site-wide banner shown at the top of every page, with a severity
    # ("info" | "warning" | "critical") that sets its color.
    banner_message: str = ""
    banner_level: str = "info"
    # Whether any signed-in user (not just admins) can browse the member
    # directory (schools attended, languages spoken). Default off — admins
    # can always see it regardless. Admin-editable from the UI.
    user_directory_visible: bool = False
    # How times are shown and entered: "24h" (14:30) or "12h" (2:30 PM). Members
    # can choose their own in their profile. Admin-editable from the UI.
    time_format: str = "24h"
    # How dates are shown and typed: YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY or
    # DD.MM.YYYY. Admin-editable from the UI.
    date_format: str = "YYYY-MM-DD"
    # The community's time zone (IANA name, e.g. "Europe/Stockholm"). Decides
    # when "today" starts and anchors calendar feeds. Admin-editable from the UI.
    time_zone: str = ""
    access_token_days: int = 7
    # "auto" (default): Secure flag follows the real connection (X-Forwarded-Proto
    # / scheme) so login works on plain http AND https. "true"/"false" force it.
    cookie_secure: str = "auto"
    rate_limit_enabled: bool = True
    # Run the in-process background loop that pulls activities from federation
    # peers. Disabled in the test suite. Interval/enablement is per-peer (DB).
    federation_sync_enabled: bool = True
    # The user-facing version stamped into PDF reports — the same value the web
    # footer shows. The Docker image bakes it in at build time (no .git in the
    # image); empty falls back to git describe, then "dev". See app/version.py.
    app_version: str = ""
    # Fetch a real basemap (the same CARTO tiles the web map uses) behind the PDF
    # report's activity map. Requires outbound network at report time; when off,
    # or when tiles can't be reached, the PDF falls back to a vector coverage map.
    report_basemap_enabled: bool = True
    # Basemap tiles for the web map and the PDF report's activity map. CARTO's
    # anonymous raster tiles now carry an "API KEY REQUIRED" watermark and are
    # being retired, so the default is keyless OpenStreetMap plus a monochrome
    # treatment (see services/basemap.py) that keeps the flat background the
    # coloured markers need. Admin-editable from the UI; point them at any
    # {z}/{x}/{y} raster provider (CARTO with your own key, Stadia, MapTiler,
    # a self-hosted server) to use something else.
    basemap_light_url: str = basemap.DEFAULT_LIGHT_URL
    basemap_dark_url: str = basemap.DEFAULT_DARK_URL
    basemap_attribution: str = basemap.DEFAULT_ATTRIBUTION
    basemap_monochrome: bool = True
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    # Photon (komoot) — free, keyless, OSM-based, built for type-ahead search
    # (unlike Nominatim's /search, which isn't meant for per-keystroke queries).
    # Powers the address autocomplete in the new-venue dialog.
    photon_url: str = "https://photon.komoot.io/api"

    model_config = {"env_file": ".env", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
