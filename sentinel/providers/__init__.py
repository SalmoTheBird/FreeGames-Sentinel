"""Built-in provider registry."""
from .base import Http, Provider
from .epic import Epic
from .gamerpower import GamerPower
from .gog import Gog
from .itch import Itch
from .steam import Steam


PLATFORM_INFO = {
    "steam": {"label": "Steam", "status": "supported"},
    "epic": {"label": "Epic Games Store", "status": "supported"},
    "gog": {"label": "GOG", "status": "supported"},
    "ubisoft": {"label": "Ubisoft Connect", "status": "unavailable"},
    "ea": {"label": "EA App", "status": "unavailable"},
    "itch": {"label": "itch.io", "status": "supported"},
    "microsoft": {"label": "Microsoft Store", "status": "unavailable"},
    "xbox": {"label": "Xbox", "status": "unavailable"},
    "playstation": {"label": "PlayStation Store", "status": "unavailable"},
    "nintendo": {"label": "Nintendo eShop", "status": "unavailable"},
    "fanatical": {"label": "Fanatical", "status": "unavailable"},
    "humble": {"label": "Humble Bundle", "status": "unavailable"},
    "prime": {"label": "Prime Gaming", "status": "unavailable"},
}


def build_providers(session) -> list[Provider]:
    http = Http(session, {
        "api.steampowered.com", "store.steampowered.com", "store-site-backend-static.ak.epicgames.com",
        "store-content.ak.epicgames.com", "catalog.gog.com", "api.gog.com", "www.gamerpower.com", "itch.io",
    })
    gamerpower = GamerPower(http)
    return [Epic(http), Steam(http), Steam(http, "weekend"), Steam(http, "catalog"), Gog(http),
            Gog(http, promotion=False), Itch(http, gamerpower), gamerpower]
