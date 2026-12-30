"""Where a connection test may point. The wizard fetches a URL typed by a person, so the address is checked before any request is made.

Always refused: anything but http(s), a URL with embedded credentials, link-local addresses (169.254.0.0/16, fe80::/10), cloud metadata names and
addresses, and unspecified, multicast or reserved addresses. Private ranges (RFC 1918, unique-local, 100.64.0.0/10) are refused unless the host is one
of the configured SAP or Maximo hosts or ONBOARDING_ALLOW_PRIVATE=1. Loopback is allowed: the mocks run there. Every address a name resolves to is
checked, so a name cannot hide a refused address behind a public one.

Residual risk: the name is resolved here and again by the HTTP client, so a hostile DNS server could answer differently the second time (rebinding).
The clients therefore also refuse redirects and use a short timeout, and the error text never carries a remote response body."""
import ipaddress
import os
import socket
from urllib.parse import urlsplit

METADATA_HOSTS = {"metadata", "metadata.google.internal", "instance-data", "instance-data.ec2.internal", "metadata.azure.internal", "metadata.tencentyun.com"}
METADATA_ADDRESSES = {ipaddress.ip_address(a) for a in ("169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254")}
SHARED = ipaddress.ip_network("100.64.0.0/10")


class TargetRefused(ValueError):
    """The URL may not be used for a connection test. The message is safe to show: it names the rule, never the target's response."""


def _resolve(host):
    return sorted({info[4][0].split("%")[0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})


def _addr(text):
    ip = ipaddress.ip_address(text)
    return ip.ipv4_mapped if getattr(ip, "ipv4_mapped", None) else ip


def _allow_private():
    return os.environ.get("ONBOARDING_ALLOW_PRIVATE", "").strip().lower() in ("1", "true", "yes")


def _host_keys(value):
    """'host', 'host:port' and URLs reduce to lower-case host and host:port forms."""
    value = str(value or "").strip().lower()
    if "://" in value:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".")
        return {host, f"{host}:{parts.port}"} if parts.port else {host}
    return {value.rstrip(".")}


def hosted_demo():
    """TORQ_HOSTED_DEMO=1 (the public demo): every connection test is limited to loopback, so visitors can only reach the bundled mocks."""
    return os.environ.get("TORQ_HOSTED_DEMO", "").strip().lower() in ("1", "true", "yes")


def refuse_demo_write(what, error=ValueError):
    """Raise `error` on the hosted demo: it has no sign-in and one shared state, so a visitor's change would reach everyone."""
    if hosted_demo():
        raise error(f"This is the hosted demo: saving {what} is turned off so every visitor sees the same example. Run Torq locally to change them.")


def has_userinfo(url):
    """True when the URL embeds credentials (http://user:secret@host). Such a URL is never used and never stored."""
    try:
        parts = urlsplit(str(url or "").strip())
        return parts.username is not None or parts.password is not None
    except ValueError:
        return "@" in str(url)  # unparseable: fail closed when it could hold credentials


def check(url, allowed_hosts=()):
    """Raise TargetRefused unless `url` may be fetched. `allowed_hosts` are the configured systems (hosts, host:port or URLs): their private
    addresses are allowed. Returns the list of resolved addresses."""
    try:
        parts = urlsplit(str(url or "").strip())
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port
    except ValueError:
        raise TargetRefused("The URL is not valid.") from None
    if parts.scheme not in ("http", "https"):
        raise TargetRefused("Only http:// and https:// URLs are allowed.")
    if not host:
        raise TargetRefused("The URL has no host.")
    if has_userinfo(url):
        raise TargetRefused("A URL with embedded credentials is not allowed.")
    if host in METADATA_HOSTS:
        raise TargetRefused("This address is not allowed (metadata service).")
    try:
        addresses = [str(_addr(host))]
    except ValueError:
        try:
            addresses = _resolve(host)
        except OSError:
            raise TargetRefused("The host name could not be resolved.") from None
        if not addresses:
            raise TargetRefused("The host name could not be resolved.")
    configured = set()
    for a in allowed_hosts or ():
        configured |= _host_keys(a)
    trusted = host in configured or (port is not None and f"{host}:{port}" in configured)
    if hosted_demo() and not all(_addr(t).is_loopback for t in addresses):
        raise TargetRefused("This is the hosted demo: connection tests may only point at the bundled mocks on 127.0.0.1.")
    for text in addresses:
        ip = _addr(text)
        if ip.is_loopback:  # checked first: ::1 also sits in IPv6's reserved ::/8
            continue
        if ip in METADATA_ADDRESSES or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            raise TargetRefused("This address is not allowed (link-local, metadata or reserved range).")
        if (ip.is_private or ip in SHARED) and not (trusted or _allow_private()):
            raise TargetRefused("Addresses on a private network are not allowed unless the host is a configured system or ONBOARDING_ALLOW_PRIVATE=1 is set.")
    return addresses
