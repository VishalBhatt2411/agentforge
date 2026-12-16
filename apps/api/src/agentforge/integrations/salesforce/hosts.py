"""Instance-URL allow-listing. Tokens are only ever sent to hosts that pass this check."""

from __future__ import annotations

from urllib.parse import urlsplit

from agentforge.integrations.salesforce.errors import UnsafeInstanceUrl

ALLOWED_HOST_SUFFIXES = (
    ".salesforce.com",
    ".force.com",
    ".cloudforce.com",
    ".salesforce.mil",
    ".salesforce-setup.com",
    ".sfcrmapps.cn",
)
LOGIN_HOSTS = frozenset({"login.salesforce.com", "test.salesforce.com"})


def validate_instance_url(url: str) -> str:
    """Return the normalised ``https://host`` origin or raise :class:`UnsafeInstanceUrl`."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or not host
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
    ):
        raise UnsafeInstanceUrl("Instance URL must be a plain https Salesforce origin.")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise UnsafeInstanceUrl("Instance URL must not contain a path, query or fragment.")
    if not host.endswith(ALLOWED_HOST_SUFFIXES):
        raise UnsafeInstanceUrl("Instance URL host is not a recognised Salesforce domain.")
    return f"https://{host}"
