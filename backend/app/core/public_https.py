"""Outbound HTTPS transport for tenant-configured model endpoints."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable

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
                "Customer model requests must stay on the configured public HTTPS origin."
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
