"""Pinned public-HTTPS transport for trusted outbound integrations."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[tuple[IPAddress, ...]]]


class UnsafeEndpointError(ValueError):
    """The requested endpoint is not safe for server-side access."""


def _canonical_hostname(hostname: str) -> str:
    try:
        return hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise UnsafeEndpointError("The endpoint hostname is invalid.") from exc


def validate_public_https_url(url: str, *, allowed_hosts: list[str] | None = None) -> str:
    """Validate an outbound URL before a pinned public-HTTPS request.

    Returns the canonical hostname. DNS/public-address validation and socket
    pinning remain the transport's responsibility immediately before connect.
    ``allowed_hosts`` is an exact-host allowlist; it deliberately has no
    wildcard syntax so a workflow cannot accidentally authorize sibling hosts.
    """
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise UnsafeEndpointError("The endpoint URL is invalid.") from exc

    if parsed.scheme != "https":
        raise UnsafeEndpointError("The endpoint must use HTTPS.")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeEndpointError("The endpoint URL must not contain credentials.")
    if not hostname:
        raise UnsafeEndpointError("The endpoint URL has no hostname.")
    if port not in (None, 443):
        raise UnsafeEndpointError("The endpoint must use HTTPS port 443.")

    canonical_hostname = _canonical_hostname(hostname)
    if allowed_hosts:
        canonical_allowed = {_canonical_hostname(host) for host in allowed_hosts if host.strip()}
        if not canonical_allowed:
            raise UnsafeEndpointError("The endpoint host allowlist is empty.")
        if canonical_hostname not in canonical_allowed:
            raise UnsafeEndpointError("The endpoint host is not in this workflow's allowlist.")
    return canonical_hostname


async def resolve_public_addresses(hostname: str, port: int = 443) -> tuple[IPAddress, ...]:
    """Resolve a hostname and reject it unless every answer is globally routable."""
    try:
        records = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
        addresses = {ipaddress.ip_address(record[4][0]) for record in records}
    except (OSError, ValueError) as exc:
        raise UnsafeEndpointError("The endpoint hostname could not be resolved.") from exc

    if not addresses or any(
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        for address in addresses
    ):
        raise UnsafeEndpointError(
            "The endpoint must resolve only to public IP addresses."
        )
    return tuple(sorted(addresses, key=lambda address: (address.version, address.packed)))


class PublicHTTPSAsyncTransport(httpx.AsyncBaseTransport):
    """Pin each request to a validated public IP while preserving TLS hostname checks.

    The request enters with the customer's hostname. Immediately before opening
    the socket, this transport resolves that hostname, rejects any non-public
    answer, replaces only the connection target with the chosen IP, and keeps
    the original Host header and TLS SNI name. DNS cannot change between the
    safety check and the connection because the socket never resolves the name.
    """

    def __init__(
        self,
        hostname: str,
        *,
        resolver: Resolver = resolve_public_addresses,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._hostname = _canonical_hostname(hostname)
        self._resolver = resolver
        self._transport = transport or httpx.AsyncHTTPTransport(
            trust_env=False,
            retries=0,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request_hostname = _canonical_hostname(request.url.host)
        request_port = request.url.port or 443
        if (
            request.url.scheme != "https"
            or request_hostname != self._hostname
            or request_port != 443
        ):
            raise UnsafeEndpointError(
                "Outbound requests must stay on the configured public HTTPS origin."
            )

        addresses = await self._resolver(self._hostname, 443)
        request.headers["host"] = (
            f"[{self._hostname}]" if ":" in self._hostname else self._hostname
        )
        request.url = request.url.copy_with(host=str(addresses[0]))
        request.extensions["sni_hostname"] = self._hostname
        return await self._transport.handle_async_request(request)

    async def aclose(self) -> None:
        await self._transport.aclose()
