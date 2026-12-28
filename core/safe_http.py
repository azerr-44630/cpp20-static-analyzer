"""Pinned, public-address-only HTTP GET helper for user-supplied URLs.

No proxy environment variables are honored. DNS is resolved once per hop and the
socket is pinned to a validated public IP, while TLS SNI/certificate checks use
the original hostname. Redirects are revalidated hop by hop.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit


class SafeHTTPError(ValueError):
    pass


@dataclass(frozen=True)
class SafeHTTPResponse:
    url: str
    status_code: int
    headers: dict[str, str]
    content: bytes
    peer_ip: str

    @property
    def text(self) -> str:
        content_type = self.headers.get("content-type", "")
        charset = "utf-8"
        for part in content_type.split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip('"\' ')
                break
        try:
            return self.content.decode(charset, errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")


_BLOCKED_SUFFIXES = (
    ".localhost", ".local", ".internal", ".lan", ".home.arpa",
    ".test", ".invalid", ".onion",
)


def _resolve_public_ip(host: str, port: int, allowed_hosts: set[str] | None = None) -> tuple[str, str]:
    if not host or any(ch.isspace() for ch in host) or "%" in host:
        raise SafeHTTPError("Invalid URL host")
    try:
        normalized = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise SafeHTTPError("Invalid internationalized host") from exc
    if not normalized or normalized in {"localhost", "localhost.localdomain"}:
        raise SafeHTTPError("Local hosts are not allowed")
    if normalized.endswith(_BLOCKED_SUFFIXES):
        raise SafeHTTPError("Local or non-public hostnames are not allowed")
    if allowed_hosts is not None and normalized not in {item.lower() for item in allowed_hosts}:
        raise SafeHTTPError("Host is not in the integration allowlist")

    try:
        literal = ipaddress.ip_address(normalized)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            raise SafeHTTPError("Private, reserved, or non-routable IP addresses are not allowed")
        return normalized, normalized

    try:
        records = socket.getaddrinfo(normalized, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SafeHTTPError("Host could not be resolved") from exc
    addresses = []
    for record in records:
        address = record[4][0].split("%", 1)[0]
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            raise SafeHTTPError("Resolver returned an invalid address") from exc
        if not parsed.is_global:
            raise SafeHTTPError("Host resolves to a private, reserved, or non-routable address")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise SafeHTTPError("Host has no usable public address")
    return normalized, addresses[0]


def safe_http_get(
    url: str,
    *,
    timeout: float = 8.0,
    max_bytes: int = 1_000_000,
    max_redirects: int = 3,
    allowed_hosts: set[str] | None = None,
) -> SafeHTTPResponse:
    """Fetch a bounded response from a public HTTP(S) host with DNS pinning."""
    if not isinstance(url, str) or len(url) > 4096:
        raise SafeHTTPError("URL must be a string of at most 4096 characters")
    if not 1 <= max_bytes <= 5_000_000:
        raise ValueError("max_bytes must be between 1 and 5,000,000")
    if not 0 <= max_redirects <= 5:
        raise ValueError("max_redirects must be between 0 and 5")
    current = url
    original_scheme = None

    for redirect_index in range(max_redirects + 1):
        try:
            parsed = urlsplit(current)
            scheme = parsed.scheme.lower()
            host = parsed.hostname
            port = parsed.port or (443 if scheme == "https" else 80)
        except ValueError as exc:
            raise SafeHTTPError("Malformed URL") from exc
        if scheme not in {"http", "https"}:
            raise SafeHTTPError("Only HTTP and HTTPS URLs are supported")
        if parsed.username is not None or parsed.password is not None:
            raise SafeHTTPError("URL credentials are not allowed")
        if parsed.fragment:
            current = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))
            continue
        if port != (443 if scheme == "https" else 80):
            raise SafeHTTPError("Only standard HTTP/HTTPS ports are allowed")
        if original_scheme is None:
            original_scheme = scheme
        if original_scheme == "https" and scheme != "https":
            raise SafeHTTPError("HTTPS-to-HTTP redirect downgrade is blocked")

        normalized_host, pinned_ip = _resolve_public_ip(host or "", port, allowed_hosts)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        host_header = f"[{normalized_host}]" if ":" in normalized_host else normalized_host

        if scheme == "https":
            connection = http.client.HTTPSConnection(
                normalized_host, port, timeout=timeout,
                context=ssl.create_default_context(),
            )
        else:
            connection = http.client.HTTPConnection(normalized_host, port, timeout=timeout)

        def pinned_connect(_address, connect_timeout=None, source_address=None):
            return socket.create_connection(
                (pinned_ip, port),
                timeout=connect_timeout if connect_timeout is not None else timeout,
                source_address=source_address,
            )

        # http.client still uses the original hostname for Host and TLS SNI,
        # but the TCP socket connects only to the address validated above.
        connection._create_connection = pinned_connect
        try:
            connection.request(
                "GET", path,
                headers={
                    "Host": host_header,
                    "User-Agent": "RSE-SafeFetcher/1.0",
                    "Accept": "text/html,application/json,text/plain,*/*",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308} and headers.get("location"):
                if redirect_index >= max_redirects:
                    raise SafeHTTPError("Too many redirects")
                next_url = urljoin(current, headers["location"])
                connection.close()
                current = next_url
                continue
            length = headers.get("content-length")
            if length:
                try:
                    content_length = int(length)
                except ValueError as exc:
                    raise SafeHTTPError("Server returned an invalid Content-Length header") from exc
                if content_length < 0 or content_length > max_bytes:
                    raise SafeHTTPError("Response exceeds the configured size limit")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise SafeHTTPError("Response exceeds the configured size limit")
            return SafeHTTPResponse(current, response.status, headers, body, pinned_ip)
        finally:
            connection.close()

    raise SafeHTTPError("Redirect handling failed")
