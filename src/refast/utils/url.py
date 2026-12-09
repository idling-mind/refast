"""URL validation and sanitization utilities."""

from __future__ import annotations

import unicodedata
import urllib.parse

_ALLOWED_SCHEMES_BASE = frozenset({"http", "https"})


def sanitize_url(
    url: str,
    *,
    allow_external: bool = True,
    allow_mailto: bool = True,
    allow_tel: bool = True,
) -> str | None:
    """Validate and sanitize a URL string, rejecting unsafe schemes and control characters.

    Allows:
    - Relative URLs (``/path``, ``./path``, ``../path``, ``#anchor``, ``?query``)
    - ``http://`` and ``https://`` URLs when *allow_external* is ``True``
    - ``mailto:`` URLs when *allow_mailto* is ``True``
    - ``tel:`` URLs when *allow_tel* is ``True``

    Rejects:
    - Non-string or empty/whitespace-only inputs
    - Any string containing ASCII or Unicode control characters (``\\x00-\\x1f``, ``\\x7f``, etc.)
    - ``javascript:``, ``vbscript:``, ``data:``, ``blob:``, ``file:``, and any other
      non-allowlisted schemes
    - Backslash-prefixed pseudo-relative paths (``\\\\evil.com``, ``/\\evil.com``, ``\\/evil.com``)
    - Protocol-relative URLs (``//evil.com``) when *allow_external* is ``False``

    Args:
        url: The candidate URL string.
        allow_external: Whether to permit absolute ``http://`` / ``https://`` and
            protocol-relative ``//`` URLs.
        allow_mailto: Whether to permit ``mailto:`` URLs.
        allow_tel: Whether to permit ``tel:`` URLs.

    Returns:
        The trimmed safe URL string, or ``None`` if the URL is rejected.
    """
    if not isinstance(url, str):
        return None

    trimmed = url.strip()
    if not trimmed:
        return None

    # Reject any control characters (prevents header/scheme obfuscation like "java\tscript:").
    for ch in trimmed:
        code = ord(ch)
        if code < 0x20 or code == 0x7F or unicodedata.category(ch)[0] == "C":
            return None

    # Reject backslash tricks browsers normalize to protocol-relative URLs.
    if trimmed.startswith(("\\\\", "/\\", "\\/")):
        return None

    try:
        parsed = urllib.parse.urlsplit(trimmed)
    except ValueError:
        return None

    scheme = parsed.scheme.lower()

    if scheme == "":
        # Protocol-relative URL (e.g. "//example.com/path")
        if trimmed.startswith("//") or parsed.netloc:
            if not allow_external:
                return None
            return trimmed

        # Reject sneaky colon before first path/query/fragment delimiter
        # (e.g. malformed scheme-like prefix that urlsplit didn't classify).
        first_delim = len(trimmed)
        for delim in ("/", "?", "#"):
            idx = trimmed.find(delim)
            if idx != -1 and idx < first_delim:
                first_delim = idx
        if ":" in trimmed[:first_delim]:
            return None

        return trimmed

    if scheme in _ALLOWED_SCHEMES_BASE:
        if not allow_external or not parsed.netloc:
            return None
        return trimmed

    if scheme == "mailto":
        return trimmed if allow_mailto else None

    if scheme == "tel":
        return trimmed if allow_tel else None

    return None
