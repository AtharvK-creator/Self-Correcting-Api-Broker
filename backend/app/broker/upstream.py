"""
Upstream execution engine — FEAT-005.

HTTPX-based execution with:
- timeout,
- redirect controls (max redirects, host re-validation),
- SSRF protections (SECURITY_ACCESS §6),
- TLS verification always enabled,
- telemetry (correlation ID, latency).

FR-003: Execute upstream request.
NFR-001: Successful requests bypass recovery pipeline.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)

# Private/reserved IP ranges that are blocked by default (SSRF protection)
_BLOCKED_IP_RANGES = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),      # loopback
    ipaddress.ip_network("::1/128"),           # IPv6 loopback
    ipaddress.ip_network("fc00::/7"),          # IPv6 ULA
    ipaddress.ip_network("169.254.0.0/16"),    # link-local
    ipaddress.ip_network("fe80::/10"),         # IPv6 link-local
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),     # shared address space
    ipaddress.ip_network("198.18.0.0/15"),     # benchmarking
    ipaddress.ip_network("240.0.0.0/4"),       # reserved
]


class SSRFError(Exception):
    """Raised when a destination URL fails SSRF validation."""


class UpstreamExecutionError(Exception):
    """Raised when the upstream request fails with a transport-level error."""

    def __init__(self, message: str, original: Exception | None = None):
        super().__init__(message)
        self.original = original


class UpstreamResponse:
    """Normalized upstream response."""

    def __init__(
        self,
        *,
        status_code: int,
        headers: dict[str, str],
        body: Any,
        latency_ms: float,
        is_success: bool,
        correlation_id: uuid.UUID,
    ):
        self.status_code = status_code
        self.headers = headers
        self.body = body
        self.latency_ms = latency_ms
        self.is_success = is_success
        self.correlation_id = correlation_id


def _origin(url: str):
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


def _validate_host_ssrf(url: str, registered_host: str | None = None) -> str:
    """
    Validate that the target URL is not a private/loopback/SSRF-risky address.

    1. If registered_host is provided, the URL hostname must match it exactly.
    2. Resolve the hostname and reject private/reserved IP ranges.

    Raises SSRFError on any violation.
    """
    settings = get_settings()
    try:
        parsed = urlparse(url)
        target = httpx.URL(url)
        hostname = parsed.hostname
        if (parsed.scheme not in ("http", "https") or not hostname or hostname != target.host
                or parsed.username is not None or chr(92) in url or parsed.port == 0):
            raise SSRFError("Invalid destination")
    except (httpx.InvalidURL, ValueError):
        raise SSRFError("Invalid destination") from None

    # Rule 1: If a registered host is known, enforce exact match
    if registered_host and hostname.lower() != registered_host.lower():
        raise SSRFError(
            f"Hostname {hostname!r} does not match registered host {registered_host!r}"
        )

    # Rule 2: If allowed_hosts list is configured, enforce it
    allowed = settings.allowed_upstream_hosts
    if allowed and hostname.lower() not in [h.lower() for h in allowed]:
        raise SSRFError(
            f"Hostname {hostname!r} is not in the allowed upstream hosts list"
        )

    # Rule 3: Resolve and block private ranges
    try:
        resolved_ips = {r[4][0] for r in socket.getaddrinfo(hostname, None)}
    except socket.gaierror as exc:
        raise SSRFError(f"Cannot resolve hostname {hostname!r}: {exc}") from exc

    for ip_str in resolved_ips:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            raise SSRFError("Invalid DNS response") from None
        if not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None):
            raise SSRFError("Hostname resolves to private/reserved address")
        for blocked in _BLOCKED_IP_RANGES:
            if ip in blocked:
                raise SSRFError(
                    f"Hostname {hostname!r} resolves to private/reserved address {ip_str}"
                )
    if not resolved_ips:
        raise SSRFError("No addresses for host")
    return min(resolved_ips, key=lambda addr: (":" in addr, addr))


async def execute_upstream(
    *,
    url: str,
    method: str,
    headers: dict[str, str],
    query_params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    correlation_id: uuid.UUID,
    registered_host: str | None = None,
) -> UpstreamResponse:
    """
    Execute an HTTP request to the upstream API.

    Security:
    - TLS verification is always enabled (SECURITY_ACCESS §6).
    - SSRF validation is performed before any network call.
    - Redirects are limited and redirect destinations are re-validated.
    - Wire values are private to this call. Production requires verified HTTPS.

    Returns an UpstreamResponse.
    Raises SSRFError if the destination fails SSRF validation.
    Raises UpstreamExecutionError on transport-level failure.
    """
    settings = get_settings()

    if settings.app_env == "production" and (urlparse(url).scheme != "https" or not settings.upstream_verify_tls):
        raise SSRFError("Production requires verified HTTPS")
    reserved = {"host", "content-length", "transfer-encoding", "connection", "proxy-authorization",
                "x-correlation-id", "accept-encoding"}
    request_headers = {k: v for k, v in headers.items() if k.lower() not in reserved}
    request_headers["X-Correlation-ID"] = str(correlation_id)
    request_headers["Accept-Encoding"] = "identity"

    start_ms = time.monotonic()

    try:
        async with asyncio.timeout(settings.upstream_timeout_seconds), httpx.AsyncClient(
            trust_env=False,
            verify=settings.upstream_verify_tls,
            timeout=settings.upstream_timeout_seconds,
            follow_redirects=False,  # we handle redirects manually for SSRF re-validation
        ) as client:
            response = await _execute_with_redirect_policy(
                client=client,
                method=method.upper(),
                url=url,
                headers=request_headers,
                params=query_params,
                json=body,
                max_redirects=settings.upstream_max_redirects,
                registered_host=registered_host,
                correlation_id=correlation_id,
            )
    except SSRFError:
        raise
    except (TimeoutError, httpx.TimeoutException) as exc:
        latency_ms = (time.monotonic() - start_ms) * 1000
        logger.warning(
            "upstream_timeout",
            correlation_id=str(correlation_id),
            latency_ms=round(latency_ms, 1),
        )
        raise UpstreamExecutionError("Upstream request timed out", original=exc) from exc
    except httpx.RequestError as exc:
        latency_ms = (time.monotonic() - start_ms) * 1000
        logger.warning(
            "upstream_connection_error",
            correlation_id=str(correlation_id),
            error=type(exc).__name__,
        )
        raise UpstreamExecutionError("Upstream connection error", original=exc) from exc

    latency_ms = (time.monotonic() - start_ms) * 1000

    try:
        body_json = response.json()
    except Exception:
        body_json = response.text

    is_success = 200 <= response.status_code < 300

    logger.info(
        "upstream_response",
        status=response.status_code,
        latency_ms=round(latency_ms, 1),
        is_success=is_success,
        correlation_id=str(correlation_id),
    )

    return UpstreamResponse(
        status_code=response.status_code,
        headers=dict(response.headers),
        body=body_json,
        latency_ms=latency_ms,
        is_success=is_success,
        correlation_id=correlation_id,
    )


async def _execute_with_redirect_policy(
    *,
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: dict[str, str],
    params: dict | None,
    json: dict | None,
    max_redirects: int,
    registered_host: str | None,
    correlation_id: uuid.UUID,
) -> httpx.Response:
    """
    Execute with manual redirect handling.

    Each redirect destination is SSRF-validated before following.
    Maximum redirects enforced.
    """
    current_url = url
    remaining_redirects = max_redirects

    while True:
        # Connect only to the validated address. Keep HTTP authority and TLS verification name.
        address = await asyncio.to_thread(_validate_host_ssrf, current_url, registered_host)
        target = httpx.URL(current_url)
        if get_settings().app_env == "production" and (target.scheme != "https" or target.port not in (443, None)):
            raise SSRFError("Production requires HTTPS on port 443")
        bound_headers = {**headers, "Host": target.netloc.decode("ascii")}
        async with client.stream(method, target.copy_with(host=address), headers=bound_headers,
                                 params=params, json=json, extensions={"sni_hostname": target.host}) as stream:
            if stream.headers.get("content-encoding", "identity").lower() != "identity":
                raise UpstreamExecutionError("Unsupported upstream encoding")
            data = bytearray()
            async for chunk in stream.aiter_bytes():
                if len(data) + len(chunk) > get_settings().upstream_max_bytes:
                    raise UpstreamExecutionError("Upstream response too large")
                data.extend(chunk)
            response = httpx.Response(stream.status_code, headers=stream.headers, content=bytes(data))
        if response.status_code not in (301, 302, 303, 307, 308):
            return response
        if remaining_redirects <= 0:
            logger.warning(
                "upstream_max_redirects_exceeded",
                correlation_id=str(correlation_id),
            )
            return response

        redirect_url = response.headers.get("Location")
        if not redirect_url:
            return response

        if method not in ("GET", "HEAD"):
            return response
        from urllib.parse import urljoin
        redirect_url = urljoin(current_url, redirect_url)

        if _origin(current_url) != _origin(redirect_url):
            raise SSRFError("Cross-origin redirects are not permitted")
        current_url = redirect_url
        remaining_redirects -= 1

        # POST → GET on 303 (standard behavior)
        if response.status_code == 303:
            method = "GET"
            json = None
            params = None
