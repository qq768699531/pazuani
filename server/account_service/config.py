import ipaddress
import re
from urllib.parse import urlsplit


def parse_config(environ):
    url = environ.get("PAZUANI_LISTEN_URL")
    db = environ.get("PAZUANI_ACCOUNT_DB")
    if not url or not db or not db.strip() or db == ":memory:":
        raise ValueError("PAZUANI_LISTEN_URL and PAZUANI_ACCOUNT_DB are required")
    try:
        parsed = urlsplit(url)
        if (any(c.isspace() for c in url) or "?" in url or "#" in url
                or parsed.scheme != "http" or not parsed.netloc or parsed.path
                or parsed.query or parsed.fragment or parsed.username is not None
                or parsed.password is not None or parsed.port is None
                or not 1 <= parsed.port <= 65535):
            raise ValueError
        ip = ipaddress.ip_address(parsed.hostname)
        if "%" in parsed.hostname:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("listen URL must be http://IP:port without a path") from None
    return str(ip), parsed.port, db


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
