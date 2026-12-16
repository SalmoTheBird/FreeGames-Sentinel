import base64
import ctypes
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr, model_validator

from sentinel.models import GuildSettings

ROOT = Path(__file__).resolve().parents[1]


def _dpapi(value: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise ValueError("Ein Windows-DPAPI-Token lässt sich nur unter demselben Windows-Konto lesen")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    buffer = ctypes.create_string_buffer(value)
    supplied = Blob(len(value), ctypes.addressof(buffer))
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob)]
    function.restype = ctypes.c_int
    if not function(ctypes.byref(supplied), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("Windows konnte das lokale Geheimnis nicht verarbeiten")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(result.data, 0, result.size)
        kernel.LocalFree(result.data)
        ctypes.memset(buffer, 0, len(value))


class Config(BaseModel):
    token: SecretStr | None = None
    command_guild_id: int | None = Field(default=None, gt=0, lt=2**64)
    region: str = "AT"
    currency: str = "EUR"
    timezone: str = "Europe/Vienna"
    data_dir: Path = ROOT / "data"
    scan_interval: int = Field(default=300, ge=300, le=3600)
    dashboard_enabled: bool = True
    dashboard_host: Literal["127.0.0.1"] = "127.0.0.1"
    dashboard_port: int = Field(default=8765, ge=1024, le=65535)
    dashboard_public_url: str | None = None
    dashboard_token: SecretStr | None = None

    @model_validator(mode="after")
    def valid(self):
        GuildSettings(guild_id="1", region=self.region, currency=self.currency, timezone=self.timezone)
        if self.dashboard_public_url:
            parts = urlsplit(self.dashboard_public_url)
            if (parts.scheme != "https" or not parts.hostname or parts.path not in ("", "/")
                    or parts.username is not None or parts.password is not None or parts.query or parts.fragment):
                raise ValueError("DASHBOARD_PUBLIC_URL benötigt eine HTTPS-Origin")
            if not self.dashboard_token or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",
                                                            self.dashboard_token.get_secret_value()):
                raise ValueError("Externer Dashboard-Zugriff benötigt einen URL-sicheren DASHBOARD_TOKEN (32–256 Zeichen)")
        return self

    @property
    def database(self):
        return self.data_dir / "sentinel.sqlite3"

    @property
    def backups(self):
        return self.data_dir / "backups"

    @property
    def dashboard_url(self):
        return f"http://{self.dashboard_host}:{self.dashboard_port}"


def load_config(*, ignore_token=False) -> Config:
    raw = dotenv_values(ROOT / ".env", interpolate=False) | dict(os.environ)
    value = lambda key, default=None: raw.get(key) or default
    token = None if ignore_token else value("DISCORD_TOKEN")
    encrypted = value("DISCORD_TOKEN_DPAPI")
    if not token and encrypted and not ignore_token:
        token = _dpapi(base64.b64decode(encrypted, validate=True), decrypt=True).decode("utf-8")
    data_dir = Path(value("DATA_DIR", "data"))
    return Config(token=token, command_guild_id=value("DISCORD_GUILD_ID"), region=value("REGION", "AT"),
                  currency=value("CURRENCY", "EUR"), timezone=value("TIMEZONE", "Europe/Vienna"),
                  data_dir=(ROOT / data_dir).resolve(), scan_interval=value("SCAN_INTERVAL", 300),
                  dashboard_enabled=value("DASHBOARD_ENABLED", "true"), dashboard_port=value("DASHBOARD_PORT", 8765),
                  dashboard_public_url=value("DASHBOARD_PUBLIC_URL"), dashboard_token=value("DASHBOARD_TOKEN"))


def store_token(token: str):
    path = ROOT / ".env"
    content = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    secrets = ("DISCORD_TOKEN", "DISCORD_TOKEN_DPAPI")
    content = [line for line in content
               if line.partition("=")[0].strip().removeprefix("export ").strip() not in secrets]
    if os.name == "nt":
        encoded = base64.b64encode(_dpapi(token.encode("utf-8"))).decode("ascii")
        content.append(f"DISCORD_TOKEN_DPAPI={encoded}")
    else:
        content.append(f"DISCORD_TOKEN={token}")
    temporary = path.with_suffix(".env.setup")
    handle = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write("\n".join(content) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
