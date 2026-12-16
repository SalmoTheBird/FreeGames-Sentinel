"""Dashboard HTTP integration with isolated SQLite test data."""

from datetime import timedelta

import httpx
import pytest

from sentinel.core.engine import Engine
from sentinel.dashboard import create_app
from sentinel.database.repository import Repository
from sentinel.models import Candidate, Kind, utcnow

GUILD = "123456789012345678"
SESSION_HEADERS = {"Origin": "http://localhost", "X-Sentinel-Request": "dashboard"}


def client(app, url="http://localhost", peer="127.0.0.1"):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 50123)),
        base_url=url,
    )


@pytest.mark.asyncio
async def test_dashboard_pages_and_real_market_queries(tmp_path):
    async with Repository(tmp_path / "dashboard-tests.sqlite") as repo:
        app = create_app(repo, Engine(repo, []))
        now = utcnow()
        base = Candidate(
            platform="epic",
            product_id="fixture",
            title="TESTDATEN · Automatisierter Dashboard-Test",
            kind=Kind.KEEP,
            source="fixture",
            region="AT",
            currency="EUR",
            url="https://store.epicgames.com/p/fixture",
            current_minor=0,
            original_minor=1499,
            ends_at=now + timedelta(days=1),
        )
        await repo.upsert_offer(base, 90, ["fixture"], [], now)
        await repo.upsert_offer(
            base.model_copy(update={"product_id": "region", "region": "DE"}), 90, ["fixture"], [], now
        )
        await repo.log("WARNING", "TESTDATEN", "synthetischer Ausfall")
        await repo.log("INFO", "TESTDATEN", "synthetische Erfolgsmeldung")
        async with client(app) as session:
            home = await session.get("/")
            assert home.status_code == 200 and '<template id="analytics">' in home.text
            assert "frame-ancestors 'none'" in home.headers["Content-Security-Policy"]
            assert home.headers["Cache-Control"] == "no-store"
            for asset in ("dashboard.js", "dashboard.css", "sentinel.ico"):
                assert (await session.get(f"/assets/{asset}")).status_code == 200

            overview = (await session.get("/api/overview")).json()
            assert overview["stats"]["total"] == 1
            assert overview["stats"]["savings_minor"] == 1499
            assert overview["recent"][0]["kind"] == Kind.KEEP
            params = {"platform": "epic", "kind": "free_to_keep", "query": "dashboard-test"}
            assert len((await session.get("/api/feed", params=params)).json()["offers"]) == 1
            assert (await session.get("/api/feed", params=params | {"offset": 1})).json()["offers"] == []
            assert (await session.get("/api/feed", params=params | {"kind": "free_weekend"})).json()["offers"] == []
            assert (await session.get("/api/feed?kind=unbekannt")).status_code == 422
            assert (await session.get("/api/feed?offset=-1")).status_code == 422
            assert (await session.get("/api/feed?status=history")).json()["offers"] == []
            assert (await session.get("/api/analytics")).json()["per_platform"] == [{"platform": "epic", "count": 1}]
            entries = (await session.get("/api/logs?level=WARNING&query=Ausfall")).json()["entries"]
            assert [entry["message"] for entry in entries] == ["synthetischer Ausfall"]
            health = (await session.get("/healthz")).json()
            assert health["dashboard"] == "ready" and not health["discord_connected"]
            assert "sources" in (await session.get("/api/sources")).json()


@pytest.mark.asyncio
async def test_settings_validate_and_persist_with_same_origin_policy(tmp_path):
    path = tmp_path / "dashboard-settings-test.sqlite"
    payload = {"timezone": "Europe/Berlin", "language": "en", "notify_end24": True}
    async with Repository(path) as repo:
        await repo.update_settings(GUILD, {"region": "DE"})
        app = create_app(repo, Engine(repo, []))
        async with client(app) as session:
            uri = f"/api/settings/{GUILD}"
            assert (await session.patch(uri, json=payload)).status_code == 403
            assert (await session.patch(
                uri, json=payload, headers=SESSION_HEADERS | {"Origin": "http://other.example"}
            )).status_code == 403
            assert (await session.patch(
                uri, json=payload, headers=SESSION_HEADERS | {"Sec-Fetch-Site": "same-site"}
            )).status_code == 403
            assert (await session.patch(
                uri, json={"timezone": "Invalid/Moon"}, headers=SESSION_HEADERS
            )).status_code == 422
            assert (await session.patch(
                uri, json={"platforms": ["nonexistent"]}, headers=SESSION_HEADERS
            )).status_code == 422
            assert (await session.patch(
                uri, json={"guild_id": "555"}, headers=SESSION_HEADERS
            )).status_code == 422
            saved = await session.patch(uri, json=payload, headers=SESSION_HEADERS)
            assert saved.status_code == 200
            assert saved.json()["region"] == "DE"
            assert saved.json()["notify_end24"]
            listed = (await session.get("/api/settings")).json()["guilds"]
            assert listed[0]["settings"]["language"] == "en"
            missing = await session.patch("/api/settings/323456789012345678", json=payload, headers=SESSION_HEADERS)
            assert missing.status_code == 404

    async with Repository(path) as repo:
        assert (await repo.get_settings(GUILD)).timezone == "Europe/Berlin"


@pytest.mark.asyncio
async def test_local_gate_and_authenticated_https_external_origin(tmp_path):
    token = "dashboard-test-fixture-credential-00000000"
    hostname = "sentinel.example.test"
    async with Repository(tmp_path / "dashboard-external-test.sqlite") as repo:
        engine = Engine(repo, [])
        local = create_app(repo, engine)
        async with client(local, f"http://{hostname}") as session:
            assert (await session.get("/")).status_code == 403
        async with client(local, peer="203.0.113.7") as session:
            assert (await session.get("/")).status_code == 403
        with pytest.raises(ValueError):
            create_app(repo, engine, public_url=f"https://{hostname}", dashboard_token="short")
        remote = create_app(repo, engine, public_url=f"https://{hostname}", dashboard_token=token)
        async with client(remote, f"http://{hostname}", peer="203.0.113.7") as session:
            assert (await session.get("/", auth=("sentinel", token))).status_code == 403
        async with client(remote, f"https://{hostname}", peer="203.0.113.7") as session:
            challenge = await session.get("/assets/dashboard.js")
            assert challenge.status_code == 401
            assert challenge.headers["WWW-Authenticate"].startswith("Basic ")
            assert (await session.get("/healthz", auth=("sentinel", "wrong"))).status_code == 401
            accepted = await session.get("/healthz", auth=("sentinel", token))
            assert accepted.status_code == 200
            assert "max-age=" in accepted.headers["Strict-Transport-Security"]
            denied = await session.get("/api/overview", auth=("sentinel", token), headers={"Sec-Fetch-Site": "cross-site"})
            assert denied.status_code == 403
