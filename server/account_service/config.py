import ipaddress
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
