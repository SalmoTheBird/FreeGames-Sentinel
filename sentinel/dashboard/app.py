"""Dashboard API and browser security policy."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
import secrets
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from starlette.staticfiles import StaticFiles

from sentinel.models import Kind

STATIC = Path(__file__).with_name("static")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SNOWFLAKE = r"^[1-9][0-9]{0,19}$"
LOCAL_HOST_HEADER = re.compile(r"(?:localhost|127.0.0.1|[::1])(?::[0-9]{1,5})?", re.I)
SAFE_PLATFORM = r"^[a-z0-9_]{1,32}$"
PlatformName = Annotated[str, StringConstraints(pattern=SAFE_PLATFORM)]
BlacklistEntry = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class GuildPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    role_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    language: Literal["de", "en"] = "de"
    region: str = Field(default="AT", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="Europe/Vienna", min_length=1, max_length=64)
    platforms: list[PlatformName] = Field(default_factory=list, max_length=25)
    kinds: list[Kind] = Field(default_factory=list, max_length=len(Kind))
    notify_upcoming: bool = True
    notify_end24: bool = False
    notify_end1: bool = False
    notify_extended: bool = True
    mark_expired: bool = True
    weekly: bool = False
    reminders: bool = True
    design: Literal["rich", "compact"] = "rich"
    blacklist: list[BlacklistEntry] = Field(default_factory=list, max_length=100)
    enabled: bool = True

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Unbekannte IANA-Zeitzone") from exc
        return value


def _public_host(public_url: str | None, token: str | None) -> str | None:
    if not public_url:
        return None
    target = urlsplit(public_url)
    try:
        target.port
    except ValueError as exc:
        raise ValueError("DASHBOARD_PUBLIC_URL enthält einen ungültigen Port") from exc
    if (
        target.scheme != "https"
        or not target.hostname
        or target.hostname in LOCAL_HOSTS
        or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]{1,5})?", target.netloc.lower())
        or target.path not in ("", "/")
        or target.query
        or target.fragment
    ):
        raise ValueError("DASHBOARD_PUBLIC_URL benötigt einen öffentlichen HTTPS-Ursprung")
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise ValueError("Für externen Zugriff braucht DASHBOARD_TOKEN mindestens 32 URL-sichere Zeichen")
    return target.netloc.lower().removesuffix(":443")


def _loopback_peer(request: Request) -> bool:
    try:
        return bool(request.client and ipaddress.ip_address(request.client.host).is_loopback)
    except ValueError:
        return False


def _is_authenticated(request: Request, token: str) -> bool:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic" or len(value) > 1024:
        return False
    try:
        credentials = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return False
    return secrets.compare_digest(credentials, f"sentinel:{token}".encode("utf-8"))


def _security_headers(response, *, external: bool):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' https:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if external:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


def create_app(repository, engine, *, dashboard_token: str | None = None, public_url: str | None = None) -> FastAPI:
    """Serve the dashboard only on loopback or its authenticated HTTPS origin."""
    public_host = _public_host(public_url, dashboard_token)
    app = FastAPI(title="FreeGames Sentinel", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def access_policy(request: Request, call_next):
        hosts = request.headers.getlist("host")
        host = hosts[0].lower() if len(hosts) == 1 else ""
        external = bool(public_host and host.removesuffix(":443") == public_host)
        secure_external = external and request.url.scheme == "https"
        normalized_host = host.removesuffix(":443" if request.url.scheme == "https" else ":80")
        origin = f"{request.url.scheme}://{normalized_host}"

        if not (external or (LOCAL_HOST_HEADER.fullmatch(host) and _loopback_peer(request))):
            response = JSONResponse({"detail": "Dashboard-Ursprung ist nicht zugelassen."}, status_code=403)
        elif external and not secure_external:
            response = JSONResponse({"detail": "Externer Zugriff benötigt HTTPS."}, status_code=403)
        elif request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
            response = JSONResponse({"detail": "Fremde Web-Ursprünge sind nicht zugelassen."}, status_code=403)
        elif dashboard_token and not _is_authenticated(request, dashboard_token):
            response = JSONResponse(
                {"detail": "Anmeldung erforderlich."},
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="FreeGames Sentinel", charset="UTF-8"'},
            )
        elif request.method not in {"GET", "HEAD"} and (
            request.headers.get("origin") != origin or request.headers.get("x-sentinel-request") != "dashboard"
        ):
            response = JSONResponse({"detail": "Änderungen sind nur vom Dashboard aus erlaubt."}, status_code=403)
        else:
            response = await call_next(request)
        return _security_headers(response, external=secure_external)

    @app.get("/", include_in_schema=False)
    async def home():
        return FileResponse(STATIC / "index.html", media_type="text/html; charset=utf-8")

    @app.get("/healthz")
    async def health():
        state = await engine.status()
        return {
            "dashboard": "ready",
            "scanner": state["state"],
            "discord_connected": state["discord_connected"],
        }

    @app.get("/api/overview")
    async def overview():
        state = await engine.status()
        market = {"region": state["region"], "currency": state["currency"]}
        return {
            "runtime": state,
            "stats": await repository.stats(**market),
            "recent": await repository.list_offers(**market, limit=4),
        }

    @app.get("/api/feed")
    async def feed(
        status: Literal["active", "upcoming", "ending", "history"] = "active",
        platform: Annotated[str | None, Query(pattern=SAFE_PLATFORM)] = None,
        kind: Kind | None = None,
        query: Annotated[str | None, Query(max_length=120)] = None,
        offset: Annotated[int, Query(ge=0, le=50_000)] = 0,
    ):
        state = await engine.status()
        size = 24
        offers = await repository.list_offers(
            status=status,
            platform=platform,
            kind=kind.value if kind else None,
            region=state["region"],
            currency=state["currency"],
            query=query,
            limit=size + 1,
            offset=offset,
        )
        return {"offers": offers[:size], "more": len(offers) > size, "offset": offset, "page_size": size}

    @app.get("/api/sources")
    async def sources():
        return await engine.status()

    @app.get("/api/analytics")
    async def analytics():
        state = await engine.status()
        return await repository.stats(region=state["region"], currency=state["currency"])

    @app.get("/api/logs")
    async def logs(
        level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] | None = None,
        query: Annotated[str | None, Query(max_length=120)] = None,
        offset: Annotated[int, Query(ge=0, le=50_000)] = 0,
    ):
        size = 50
        entries = await repository.list_logs(level=level, query=query, limit=size + 1, offset=offset)
        return {"entries": entries[:size], "more": len(entries) > size, "offset": offset, "page_size": size}

    @app.get("/api/settings")
    async def settings():
        state = await engine.status()
        configured = {str(item.guild_id): item for item in await repository.list_settings()}
        names = {str(item["id"]): item["name"] for item in state["discord_guilds"]}
        guilds = []
        for guild_id in configured.keys() | names.keys():
            guilds.append(
                {
                    "id": guild_id,
                    "name": names.get(guild_id),
                    "settings": configured.get(guild_id) or await repository.get_settings(guild_id),
                }
            )
        return {"guilds": sorted(guilds, key=lambda row: (row["name"] or "").casefold()), "runtime": state}

    @app.patch("/api/settings/{guild_id}")
    async def save_settings(guild_id: str, patch: GuildPatch):
        if not re.fullmatch(SNOWFLAKE, guild_id):
            raise HTTPException(422, "Ungültige Discord-Server-ID.")
        state = await engine.status()
        known = any(str(guild["id"]) == guild_id for guild in state["discord_guilds"])
        if not known and not any(str(guild.guild_id) == guild_id for guild in await repository.list_settings()):
            raise HTTPException(404, "Discord-Server wurde nicht gefunden.")
        changes = patch.model_dump(mode="json", exclude_unset=True)
        allowlisted = {platform for source in state["sources"] for platform in source["platforms"]}
        if "platforms" in changes:
            previous = await repository.get_settings(guild_id)
            if set(changes["platforms"]) - (allowlisted | set(previous.platforms)):
                raise HTTPException(422, "Unbekannte Gaming-Plattform.")
        try:
            return await repository.update_settings(guild_id, changes)
        except ValueError as exc:
            raise HTTPException(422, "Server-Einstellungen sind ungültig.") from exc

    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    return app
