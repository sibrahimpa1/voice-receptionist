"""Outgoing requests to addresses a user typed in. A webhook URL could point back into our own network (a database, a
cloud metadata service), so the address is checked when it is saved and again when it is used: https only, a public
address only, connected to the very address that was checked (a second DNS answer can't swap it), no redirects."""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit


class Blocked(ValueError):
    pass


def _public(ip):
    a = ipaddress.ip_address(ip.split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a
    return a.is_global and not a.is_multicast


def check_url(url):
    """The parts of an acceptable URL, or Blocked with the reason."""
    if not isinstance(url, str) or len(url) > 500 or any(c.isspace() or ord(c) < 32 for c in url):
        raise Blocked("not a valid URL")
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        raise Blocked("not a valid URL")
    if u.scheme != "https":
        raise Blocked("webhook URLs must use https")
    host = (u.hostname or "").rstrip(".").lower()
    if not host or u.username or u.password:
        raise Blocked("webhook URLs need a host name and no user name or password")
    if port not in (None, 443, 8443):
        raise Blocked("webhook URLs must use port 443 or 8443")
    try:
        ok = _public(host)
    except ValueError:  # a name, not an address
        ok = "." in host and not host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa")) and not host.replace(".", "").isdigit()
    if not ok:
        raise Blocked("webhook URLs must point to a public address")
    return host, port or 443, (u.path or "/") + (f"?{u.query}" if u.query else "")


def resolve(host, port, lookup=socket.getaddrinfo):
    ips = [r[4][0] for r in lookup(host, port, type=socket.SOCK_STREAM)]
    if not ips or not all(_public(i) for i in ips):
        raise Blocked(f"{host} does not resolve to a public address")
    return ips[0]


def post(url, body, headers, timeout=10.0, lookup=socket.getaddrinfo, connect=socket.create_connection):
    """POST once, no redirects. Returns the status; the caller decides what a failure means."""
    host, port, path = check_url(url)
    ip = resolve(host, port, lookup)
    conn = http.client.HTTPSConnection(host, port, timeout=timeout)
    conn.sock = ssl.create_default_context().wrap_socket(connect((ip, port), timeout), server_hostname=host)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json", "User-Agent": "switchboard-webhooks", **headers})
        r = conn.getresponse()
        r.read(4096)
        return r.status
    finally:
        conn.close()
