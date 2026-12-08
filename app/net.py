"""Tell a lost internet connection apart from a real error, and wait for it to come back."""

from __future__ import annotations

import errno
import socket

import httpx

_TEXT = ("name resolution", "name or service not known", "network is unreachable", "no route to host",
         "connection refused", "temporarily unavailable", "getaddrinfo failed", "nodename nor servname")


class NetworkDown(Exception):
    """The internet (or the website) could not be reached."""


def is_network_error(exc: BaseException) -> bool:
    seen = 0
    while exc is not None and seen < 6:
        if isinstance(exc, NetworkDown):
            return True
        if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                            httpx.PoolTimeout, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError,
                            socket.gaierror, ConnectionError)):
            return True
        if isinstance(exc, OSError) and exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
            return True
        if any(t in str(exc).lower() for t in _TEXT):
            return True
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return False


def internet_ok(timeout: float = 6.0) -> bool:
    """True when StarTech answers at all (any HTTP status)."""
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False) as c:
            c.head("https://www.startech.com.bd/")
        return True
    except Exception:  # noqa: BLE001
        return False
