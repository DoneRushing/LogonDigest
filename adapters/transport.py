"""TLS policy for the source-only directory and HTTP adapters."""

import ssl
import urllib.error
import urllib.request
from typing import Any

from logondigest.config import check_dc, require_https


def directory_server(host: str) -> Any:
    from ldap3 import NONE, Server, Tls

    check_dc(host)
    server = Server(
        host,
        port=636,
        use_ssl=True,
        tls=Tls(validate=ssl.CERT_REQUIRED, sni=host),
        get_info=NONE,
        allowed_referral_hosts=[],
        connect_timeout=8,
    )
    if not server.ssl or server.port != 636:
        raise ValueError("Unsafe directory transport.")
    return server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never replay a credential or a report to a redirect destination."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def http(
    url: str,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 60,
) -> tuple[int, bytes]:
    require_https(url)
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    opener = urllib.request.build_opener(
        NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context())
    )
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, b""
    except OSError:
        return 0, b""
