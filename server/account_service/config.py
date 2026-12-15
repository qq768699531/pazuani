import re
from urllib.parse import urlsplit


def game_origins(environ):
    origins = []
    for value in filter(None, (item.strip() for item in environ.get("PAZUANI_GAME_ORIGINS", "").split(","))):
        parsed = urlsplit(value)
        try:
            if (not re.fullmatch(r"https?://(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]+)(?::[0-9]{1,5})?", value)
                    or parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None
                    or parsed.path or parsed.query or parsed.fragment
                    or parsed.port is not None and not 1 <= parsed.port <= 65535
                    or value != f"{parsed.scheme}://{parsed.netloc}"
                    or parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1")):
                raise ValueError
        except ValueError:
            raise ValueError("invalid game origin") from None
        origins.append(value)
    return origins
