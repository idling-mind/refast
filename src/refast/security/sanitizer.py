"""Input sanitization for Refast.

Provides XSS prevention and input validation through HTML5 parser-based
sanitization (``nh3``), HTML entity escaping, and schema-based validation.

Example:
    Using InputSanitizer:

    ```python
    from refast.security import InputSanitizer, SanitizeConfig, sanitize

    sanitizer = InputSanitizer()

    # Sanitize a string (strips all tags and scripts by default)
    safe = sanitizer.sanitize("<script>alert('xss')</script>Hello")
    # Returns: "Hello"

    # Allow a safe subset of HTML tags
    rich = InputSanitizer(SanitizeConfig(allowed_tags=["b", "i", "a"]))
    safe_html = rich.sanitize('<b>Hi</b> <img src=x onerror=alert(1)>')
    # Returns: "<b>Hi</b> "

    # Validate against schema
    validated = InputSanitizer.validate(
        {"email": "test@example.com", "name": "<script>"},
        schema={
            "email": {"type": "email", "required": True},
            "name": {"type": "string", "max_length": 100, "sanitize_html": True},
        }
    )

    # Use decorator for automatic sanitization of str, list, dict, BaseModel
    @app.post("/submit")
    @sanitize
    async def submit(data: dict):
        # data is automatically sanitized
        pass
    ```
"""

from __future__ import annotations

import html
import inspect
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any

import nh3
from pydantic import BaseModel

_SAFE_URL_SCHEMES: set[str] = {"http", "https", "mailto", "tel"}
_DANGEROUS_TAGS: frozenset[str] = frozenset(
    {"script", "style", "iframe", "object", "embed", "applet", "base", "meta", "link"}
)

# Linear-time patterns for bare dangerous URL schemes (handling embedded whitespace/control chars)
_JS_SCHEME_RE = re.compile(
    r"j[\x00-\x20]*a[\x00-\x20]*v[\x00-\x20]*a[\x00-\x20]*s[\x00-\x20]*c"
    r"[\x00-\x20]*r[\x00-\x20]*i[\x00-\x20]*p[\x00-\x20]*t[\x00-\x20]*:",
    re.IGNORECASE,
)
_VBS_SCHEME_RE = re.compile(
    r"v[\x00-\x20]*b[\x00-\x20]*s[\x00-\x20]*c[\x00-\x20]*r[\x00-\x20]*i"
    r"[\x00-\x20]*p[\x00-\x20]*t[\x00-\x20]*:",
    re.IGNORECASE,
)
_DATA_HTML_SCHEME_RE = re.compile(
    r"d[\x00-\x20]*a[\x00-\x20]*t[\x00-\x20]*a[\x00-\x20]*:[\x00-\x20]*t"
    r"[\x00-\x20]*e[\x00-\x20]*x[\x00-\x20]*t[\x00-\x20]*/[\x00-\x20]*h"
    r"[\x00-\x20]*t[\x00-\x20]*m[\x00-\x20]*l",
    re.IGNORECASE,
)

# Anchored with \A and \Z so trailing newlines, whitespace, and control chars are rejected
_EMAIL_RE = re.compile(
    r"\A[^\s@<>\"',;:\x00-\x1f\x7f]+@[^\s@<>\"',;:\x00-\x1f\x7f]+\.[^\s@<>\"',;:\x00-\x1f\x7f]+\Z"
)


def _strip_dangerous_schemes(text: str) -> str:
    """Neutralize bare dangerous URL schemes (javascript:, vbscript:, data:text/html)."""
    text = _JS_SCHEME_RE.sub("", text)
    text = _VBS_SCHEME_RE.sub("", text)
    text = _DATA_HTML_SCHEME_RE.sub("", text)
    return text


def _truncate_without_splitting_entity(text: str, max_length: int) -> str:
    """Truncate HTML-escaped text to at most ``max_length`` without leaving a dangling entity."""
    if len(text) <= max_length:
        return text
    truncated = text[:max_length]
    amp_idx = truncated.rfind("&")
    if amp_idx != -1:
        semi_idx = truncated.find(";", amp_idx)
        if semi_idx == -1:
            truncated = truncated[:amp_idx]
    return truncated


@dataclass
class SanitizeConfig:
    """
    Configuration for input sanitization.

    Attributes:
        strip_tags: Whether to remove HTML tags (default: True)
        escape_html: Whether to escape HTML entities (default: True)
        max_length: Maximum allowed string length before HTML escaping (None = no limit)
        allowed_tags: Optional list of allowed HTML tags (None = strip all when strip_tags=True)
        strip_scripts: Whether to remove script tags, event handlers, and dangerous URLs
            (default: True)
    """

    strip_tags: bool = True
    escape_html: bool = True
    max_length: int | None = None
    allowed_tags: list[str] | None = None
    strip_scripts: bool = True


class InputSanitizer:
    """
    Parser-based input sanitizer using ``nh3`` for preventing XSS and injection attacks.

    Removes dangerous HTML content using a full HTML5 parser including:
    - Script tags (including nested, malformed, or unclosed ``<script>`` tags)
    - Event handlers (quoted, unquoted, ``<svg/onload=...>``, etc.)
    - Dangerous URL schemes (``javascript:``, ``java\\tscript:``, ``vbscript:``, ``data:text/html``)
    - Disallowed HTML tags while honoring ``SanitizeConfig.allowed_tags``

    Args:
        config: Optional SanitizeConfig for customization
    """

    def __init__(self, config: SanitizeConfig | None = None):
        self.config = config or SanitizeConfig()

    def sanitize(self, value: str, config: SanitizeConfig | None = None) -> str:
        """
        Sanitize a string value.

        Uses ``nh3.clean`` for HTML parsing/sanitization, applies ``max_length``
        truncation BEFORE ``html.escape()`` so HTML entities are never corrupted.

        Args:
            value: The input string to sanitize
            config: Optional config override

        Returns:
            Sanitized string
        """
        if not isinstance(value, str):
            return value

        cfg = config or self.config
        result = value

        # Case 1: Explicit non-empty allowed_tags — preserve only allowed safe tags via nh3
        if cfg.allowed_tags:
            allowed: set[str] = {
                tag.strip().lower()
                for tag in cfg.allowed_tags
                if isinstance(tag, str) and tag.strip()
            }
            if cfg.strip_scripts:
                allowed -= _DANGEROUS_TAGS
            clean_content = ({"script", "style"} - allowed) if cfg.strip_scripts else set()
            result = nh3.clean(
                result,
                tags=allowed,
                url_schemes=_SAFE_URL_SCHEMES,
                clean_content_tags=clean_content,
            )
            if cfg.strip_scripts:
                result = _strip_dangerous_schemes(result)
            if cfg.max_length is not None and len(result) > cfg.max_length:
                truncated = _truncate_without_splitting_entity(result, cfg.max_length)
                # Re-clean to ensure any truncated open tags are cleanly closed
                result = nh3.clean(
                    truncated,
                    tags=allowed,
                    url_schemes=_SAFE_URL_SCHEMES,
                    clean_content_tags=clean_content,
                )
            return result

        # Case 2: Strip all HTML tags (default)
        if cfg.strip_tags:
            clean_content = {"script", "style"} if cfg.strip_scripts else set()
            cleaned = nh3.clean(
                result,
                tags=set(),
                url_schemes=_SAFE_URL_SCHEMES,
                clean_content_tags=clean_content,
            )

            if cfg.escape_html:
                # Unescape nh3 text serialization so we can apply max_length cleanly
                # before html.escape() without double-escaping or corrupting entities.
                plain = html.unescape(cleaned)
                if cfg.strip_scripts:
                    plain = _strip_dangerous_schemes(plain)
                if cfg.max_length is not None and len(plain) > cfg.max_length:
                    plain = plain[: cfg.max_length]
                return html.escape(plain, quote=True)

            # escape_html=False: keep nh3-cleaned text (never resurrect &lt;script&gt;)
            result = _strip_dangerous_schemes(cleaned) if cfg.strip_scripts else cleaned
            if cfg.max_length is not None and len(result) > cfg.max_length:
                result = _truncate_without_splitting_entity(result, cfg.max_length)
            return result

        # Case 3: strip_tags=False and allowed_tags is None
        if cfg.strip_scripts:
            result = nh3.clean(
                result,
                url_schemes=_SAFE_URL_SCHEMES,
                clean_content_tags={"script", "style"},
            )
            result = _strip_dangerous_schemes(result)

        if cfg.max_length is not None and len(result) > cfg.max_length:
            if cfg.escape_html:
                result = result[: cfg.max_length]
            else:
                result = _truncate_without_splitting_entity(result, cfg.max_length)

        if cfg.escape_html:
            result = html.escape(result, quote=True)

        return result

    def sanitize_value(
        self,
        value: Any,
        config: SanitizeConfig | None = None,
    ) -> Any:
        """
        Recursively sanitize a value (str, dict, list, tuple, or Pydantic BaseModel).

        Non-string primitives and unknown objects are returned unchanged.

        Args:
            value: Value to sanitize
            config: Optional config override

        Returns:
            Sanitized value
        """
        if isinstance(value, str):
            return self.sanitize(value, config)
        if isinstance(value, dict):
            return self.sanitize_dict(value, config)
        if isinstance(value, list):
            return self._sanitize_list(value, config)
        if isinstance(value, tuple):
            return tuple(self.sanitize_value(item, config) for item in value)
        if isinstance(value, BaseModel):
            return self.sanitize_model(value, config)
        return value

    def sanitize_model(
        self,
        model: BaseModel,
        config: SanitizeConfig | None = None,
    ) -> BaseModel:
        """
        Recursively sanitize all fields (including extra fields) of a Pydantic BaseModel.

        Args:
            model: Pydantic BaseModel instance
            config: Optional config override

        Returns:
            New BaseModel copy with sanitized field values
        """
        updates: dict[str, Any] = {}
        for field_name in type(model).model_fields:
            field_val = getattr(model, field_name)
            updates[field_name] = self.sanitize_value(field_val, config)
        if model.model_extra:
            for extra_key, extra_val in model.model_extra.items():
                updates[extra_key] = self.sanitize_value(extra_val, config)
        return model.model_copy(update=updates)

    def sanitize_dict(
        self,
        data: dict[str, Any],
        config: SanitizeConfig | None = None,
    ) -> dict[str, Any]:
        """
        Recursively sanitize a dictionary.

        Sanitizes all string values in the dictionary, including
        nested dictionaries, lists, tuples, and Pydantic BaseModels.

        Args:
            data: Dictionary to sanitize
            config: Optional config override

        Returns:
            New dictionary with sanitized values
        """
        return {key: self.sanitize_value(value, config) for key, value in data.items()}

    def _sanitize_list(
        self,
        data: list[Any],
        config: SanitizeConfig | None = None,
    ) -> list[Any]:
        """
        Recursively sanitize a list.

        Args:
            data: List to sanitize
            config: Optional config override

        Returns:
            New list with sanitized values
        """
        return [self.sanitize_value(item, config) for item in data]

    @staticmethod
    def validate(
        data: dict[str, Any],
        schema: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Validate and sanitize input against a schema.

        Supports type validation, required fields, length constraints,
        and automatic sanitization.

        Args:
            data: Input data dictionary
            schema: Validation schema

        Returns:
            Validated and sanitized data

        Raises:
            ValueError: If validation fails

        Schema field options:
            - type: "string", "email", "int"/"integer", "float"/"number"
            - required: bool (default False)
            - max_length: int (for strings)
            - min_length: int (for strings)
            - sanitize_html: bool (default True for strings)
        """
        sanitizer = InputSanitizer()
        result: dict[str, Any] = {}
        errors: list[str] = []

        for field_name, rules in schema.items():
            value = data.get(field_name)

            # Check required
            if rules.get("required") and value is None:
                errors.append(f"{field_name} is required")
                continue

            if value is None:
                continue

            # Type validation
            field_type = rules.get("type", "string")

            if field_type == "email":
                if not isinstance(value, str) or not _EMAIL_RE.match(value):
                    errors.append(f"{field_name} is not a valid email")
                    continue

            elif field_type in ("int", "integer"):
                if isinstance(value, bool):
                    errors.append(f"{field_name} must be an integer")
                    continue
                try:
                    value = int(value)
                except (ValueError, TypeError):
                    errors.append(f"{field_name} must be an integer")
                    continue

            elif field_type in ("float", "number"):
                if isinstance(value, bool):
                    errors.append(f"{field_name} must be a number")
                    continue
                try:
                    value = float(value)
                except (ValueError, TypeError):
                    errors.append(f"{field_name} must be a number")
                    continue
                if not math.isfinite(value):
                    errors.append(f"{field_name} must be a finite number")
                    continue

            # String sanitization and validation
            if isinstance(value, str):
                max_length = rules.get("max_length")
                if rules.get("sanitize_html", True):
                    field_cfg = SanitizeConfig(max_length=max_length)
                    value = sanitizer.sanitize(value, config=field_cfg)
                elif max_length is not None and len(value) > max_length:
                    value = value[:max_length]

                # Min length
                min_length = rules.get("min_length")
                if min_length is not None and len(value) < min_length:
                    errors.append(f"{field_name} must be at least {min_length} characters")
                    continue

            result[field_name] = value

        if errors:
            raise ValueError("; ".join(errors))

        return result


def sanitize(
    func: Callable[..., Any] | None = None,
    *,
    config: SanitizeConfig | None = None,
) -> Callable[..., Any]:
    """
    Decorator to automatically sanitize ``str``, ``list``, ``dict``, and
    Pydantic ``BaseModel`` arguments in both ``*args`` and ``**kwargs``.

    Can be used as ``@sanitize`` or ``@sanitize(config=SanitizeConfig(...))``,
    and supports both ``async def`` and synchronous ``def`` functions.

    Example:
        ```python
        @app.post("/submit")
        @sanitize
        async def submit(payload: UserInput, note: str = ""):
            # Both payload (BaseModel) and note (str) are sanitized
            pass
        ```

    Args:
        func: The function to wrap (when used without parentheses)
        config: Optional SanitizeConfig override

    Returns:
        Decorated function with automatic sanitization
    """
    sanitizer = InputSanitizer(config=config)

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        if inspect.iscoroutinefunction(f):

            @wraps(f)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                sanitized_args = tuple(sanitizer.sanitize_value(arg) for arg in args)
                sanitized_kwargs = {
                    key: sanitizer.sanitize_value(value) for key, value in kwargs.items()
                }
                return await f(*sanitized_args, **sanitized_kwargs)

            return async_wrapper

        @wraps(f)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            sanitized_args = tuple(sanitizer.sanitize_value(arg) for arg in args)
            sanitized_kwargs = {
                key: sanitizer.sanitize_value(value) for key, value in kwargs.items()
            }
            return f(*sanitized_args, **sanitized_kwargs)

        return sync_wrapper

    if func is not None:
        return decorator(func)
    return decorator
