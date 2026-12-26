"""Shared redaction for web evidence."""
from urllib.parse import urlsplit, urlunsplit


def public_source(url):
    try:
        p = urlsplit(url)
        if p.scheme in ("http", "https") and p.hostname and not p.username and not p.password:
            return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except ValueError:
        pass
    return ""
