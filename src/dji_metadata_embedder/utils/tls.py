"""``urlopen`` with the certificate check left to Windows on Windows.

Python only trusts the root certificates already in the Windows store, and a
fresh Windows fetches most roots on first use. Python never triggers that
fetch, so a download can fail with ``CERTIFICATE_VERIFY_FAILED`` (#616).
Every download in the package goes through here.
"""

from __future__ import annotations

import platform
import ssl
import urllib.request


def tls_context() -> ssl.SSLContext | None:
    """Verify through Windows, which fetches a root it does not have yet (#616).

    ``None`` keeps Python's default elsewhere.
    """
    if platform.system() != "Windows":
        return None
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def urlopen(request: str | urllib.request.Request, timeout: float):
    """:func:`urllib.request.urlopen` with :func:`tls_context`."""
    return urllib.request.urlopen(request, timeout=timeout, context=tls_context())
