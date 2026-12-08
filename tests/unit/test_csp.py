"""Tests for Content Security Policy module."""

from __future__ import annotations

import pytest

from refast.security.csp import ContentSecurityPolicy


class TestContentSecurityPolicy:
    """Tests for ContentSecurityPolicy class."""

    def test_default_policy(self) -> None:
        """Test default CSP policy."""
        csp = ContentSecurityPolicy()
        header = csp.to_header()

        assert "default-src 'self'" in header

    def test_custom_directives(self) -> None:
        """Test custom directive values."""
        csp = ContentSecurityPolicy(
            default_src=["'self'", "https:"],
            script_src=["'self'", "'unsafe-inline'"],
            style_src=["'self'", "'unsafe-inline'", "https://fonts.googleapis.com"],
        )
        header = csp.to_header()

        assert "default-src 'self' https:" in header
        assert "script-src 'self' 'unsafe-inline'" in header
        assert "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com" in header

    def test_connect_src_websocket(self) -> None:
        """Test connect-src with WebSocket support."""
        csp = ContentSecurityPolicy(
            connect_src=["'self'", "wss:", "ws:"],
        )
        header = csp.to_header()

        assert "connect-src 'self' wss: ws:" in header

    def test_img_src_data_uri(self) -> None:
        """Test img-src with data URIs."""
        csp = ContentSecurityPolicy(
            img_src=["'self'", "data:", "https:"],
        )
        header = csp.to_header()

        assert "img-src 'self' data: https:" in header

    def test_font_src(self) -> None:
        """Test font-src directive."""
        csp = ContentSecurityPolicy(
            font_src=["'self'", "https://fonts.gstatic.com"],
        )
        header = csp.to_header()

        assert "font-src 'self' https://fonts.gstatic.com" in header

    def test_media_src(self) -> None:
        """Test media-src directive."""
        csp = ContentSecurityPolicy(
            media_src=["'self'", "https://media.example.com"],
        )
        header = csp.to_header()

        assert "media-src 'self' https://media.example.com" in header

    def test_object_src(self) -> None:
        """Test object-src directive."""
        csp = ContentSecurityPolicy(
            object_src=["'none'"],
        )
        header = csp.to_header()

        assert "object-src 'none'" in header

    def test_frame_src(self) -> None:
        """Test frame-src directive."""
        csp = ContentSecurityPolicy(
            frame_src=["'self'", "https://youtube.com"],
        )
        header = csp.to_header()

        assert "frame-src 'self' https://youtube.com" in header

    def test_frame_ancestors(self) -> None:
        """Test frame-ancestors directive."""
        csp = ContentSecurityPolicy(
            frame_ancestors=["'none'"],
        )
        header = csp.to_header()

        assert "frame-ancestors 'none'" in header

    def test_base_uri(self) -> None:
        """Test base-uri directive."""
        csp = ContentSecurityPolicy(
            base_uri=["'self'"],
        )
        header = csp.to_header()

        assert "base-uri 'self'" in header

    def test_form_action(self) -> None:
        """Test form-action directive."""
        csp = ContentSecurityPolicy(
            form_action=["'self'"],
        )
        header = csp.to_header()

        assert "form-action 'self'" in header

    def test_report_uri(self) -> None:
        """Test report-uri directive."""
        csp = ContentSecurityPolicy(
            report_uri="https://example.com/csp-report",
        )
        header = csp.to_header()

        assert "report-uri https://example.com/csp-report" in header

    def test_report_to(self) -> None:
        """Test report-to directive."""
        csp = ContentSecurityPolicy(
            report_to="csp-endpoint",
        )
        header = csp.to_header()

        assert "report-to csp-endpoint" in header

    def test_upgrade_insecure_requests(self) -> None:
        """Test upgrade-insecure-requests directive."""
        csp = ContentSecurityPolicy(
            upgrade_insecure_requests=True,
        )
        header = csp.to_header()

        assert "upgrade-insecure-requests" in header

    def test_block_all_mixed_content(self) -> None:
        """Test block-all-mixed-content directive."""
        csp = ContentSecurityPolicy(
            block_all_mixed_content=True,
        )
        header = csp.to_header()

        assert "block-all-mixed-content" in header

    def test_multiple_directives_semicolon_separated(self) -> None:
        """Test that directives are semicolon-separated."""
        csp = ContentSecurityPolicy(
            default_src=["'self'"],
            script_src=["'self'"],
            style_src=["'self'"],
        )
        header = csp.to_header()

        assert ";" in header
        parts = header.split(";")
        assert len(parts) >= 3


class TestContentSecurityPolicyPresets:
    """Tests for CSP preset policies."""

    def test_strict_policy(self) -> None:
        """Test strict CSP preset."""
        csp = ContentSecurityPolicy.strict()
        header = csp.to_header()

        # Strict should use 'none' as default
        assert "default-src 'none'" in header
        # Should block framing
        assert "frame-ancestors 'none'" in header
        # Should upgrade insecure requests
        assert "upgrade-insecure-requests" in header
        # Should have 'self' for common resources
        assert "script-src 'self'" in header
        assert "style-src 'self'" in header

    def test_refast_policy(self) -> None:
        """Test Refast-optimized CSP preset."""
        csp = ContentSecurityPolicy.for_refast()
        header = csp.to_header()

        # Should allow self
        assert "default-src 'self'" in header
        # Should allow inline scripts for React
        assert "'unsafe-inline'" in header
        # Should allow WebSocket connections
        assert "wss:" in header
        assert "ws:" in header
        # Should allow data URIs for images
        assert "data:" in header

    def test_permissive_policy(self) -> None:
        """Test permissive CSP preset."""
        csp = ContentSecurityPolicy.permissive()
        header = csp.to_header()

        # Should be very permissive
        assert "'unsafe-inline'" in header
        assert "'unsafe-eval'" in header
        assert "https:" in header


class TestContentSecurityPolicyWithNonce:
    """Tests for CSP nonce support."""

    def test_with_nonce_adds_to_script_src(self) -> None:
        """Test that nonce is added to script-src."""
        csp = ContentSecurityPolicy(
            script_src=["'self'"],
        )

        new_csp = csp.with_nonce("abc123")
        header = new_csp.to_header()

        assert "'nonce-abc123'" in header
        assert "'self'" in header

    def test_with_nonce_adds_to_style_src(self) -> None:
        """Test that nonce is added to style-src."""
        csp = ContentSecurityPolicy(
            style_src=["'self'"],
        )

        new_csp = csp.with_nonce("xyz789")
        header = new_csp.to_header()

        assert "'nonce-xyz789'" in header

    def test_with_nonce_uses_default_src_if_no_script_src(self) -> None:
        """Test nonce uses default-src when script-src not set."""
        csp = ContentSecurityPolicy(
            default_src=["'self'"],
        )

        new_csp = csp.with_nonce("test123")

        # Should create script-src from default-src + nonce
        assert "'nonce-test123'" in new_csp.script_src
        assert "'self'" in new_csp.script_src

    def test_with_nonce_preserves_other_directives(self) -> None:
        """Test that with_nonce preserves other directives."""
        csp = ContentSecurityPolicy(
            default_src=["'self'"],
            img_src=["'self'", "data:"],
            connect_src=["'self'", "wss:"],
            upgrade_insecure_requests=True,
        )

        new_csp = csp.with_nonce("nonce123")
        header = new_csp.to_header()

        assert "img-src 'self' data:" in header
        assert "connect-src 'self' wss:" in header
        assert "upgrade-insecure-requests" in header

    def test_with_nonce_returns_new_instance(self) -> None:
        """Test that with_nonce returns a new instance."""
        csp = ContentSecurityPolicy()
        new_csp = csp.with_nonce("test")

        assert csp is not new_csp
        # Original should not be modified
        assert "'nonce-test'" not in csp.to_header()
        assert "'nonce-test'" in new_csp.to_header()

    def test_with_nonce_does_not_duplicate(self) -> None:
        """Test that nonce is not duplicated if already present in script-src."""
        csp = ContentSecurityPolicy(
            script_src=["'self'", "'nonce-existing'"],
            style_src=["'self'", "'nonce-existing'"],
        )

        new_csp = csp.with_nonce("existing")

        # Each directive should have nonce only once
        assert new_csp.script_src.count("'nonce-existing'") == 1
        assert new_csp.style_src.count("'nonce-existing'") == 1

    def test_with_nonce_shallow_copies_all_lists(self) -> None:
        """Test that mutating any list on the returned CSP does not mutate the original."""
        csp = ContentSecurityPolicy(
            default_src=["'self'"],
            script_src=["'self'"],
            style_src=["'self'"],
            img_src=["'self'", "data:"],
            font_src=["'self'"],
            connect_src=["'self'", "wss:"],
            media_src=["'self'"],
            object_src=["'none'"],
            frame_src=["'self'"],
            frame_ancestors=["'self'"],
            base_uri=["'self'"],
            form_action=["'self'"],
        )
        new_csp = csp.with_nonce("nonce123")

        for attr in (
            "default_src",
            "script_src",
            "style_src",
            "img_src",
            "font_src",
            "connect_src",
            "media_src",
            "object_src",
            "frame_src",
            "frame_ancestors",
            "base_uri",
            "form_action",
        ):
            orig_list = getattr(csp, attr)
            new_list = getattr(new_csp, attr)
            assert new_list is not orig_list
            new_list.append("https://mutated.example.com")
            assert "https://mutated.example.com" not in orig_list


class TestContentSecurityPolicyHardening:
    """Tests for CSP injection validation and nonce-based Refast preset."""

    def test_for_refast_includes_base_uri_and_object_src(self) -> None:
        """Test for_refast always includes base-uri 'self' and object-src 'none'."""
        csp = ContentSecurityPolicy.for_refast()
        header = csp.to_header()

        assert "base-uri 'self'" in header
        assert "object-src 'none'" in header

    def test_for_refast_with_nonce_omits_unsafe_inline_in_scripts(self) -> None:
        """Test for_refast(nonce=...) uses strict nonce in script-src without 'unsafe-inline'."""
        csp = ContentSecurityPolicy.for_refast(nonce="abcDEF123_-")
        header = csp.to_header()

        assert "script-src 'self' 'nonce-abcDEF123_-'" in header
        assert "style-src 'self' 'unsafe-inline'" in header
        script_directive = next(
            p.strip() for p in header.split(";") if p.strip().startswith("script-src")
        )
        assert "'unsafe-inline'" not in script_directive
        assert "base-uri 'self'" in header
        assert "object-src 'none'" in header

    @pytest.mark.parametrize(
        "bad_token",
        [
            "'self'; script-src 'unsafe-inline'",
            "https://example.com,https://evil.com",
            "https://example.com\r\nX-Injected: 1",
            "https://example.com\nfoo",
            "https://example.com\x00",
            "'self' https://evil.com",
            "",
        ],
    )
    def test_rejects_injection_in_directive_tokens(self, bad_token: str) -> None:
        """Test directive tokens containing injection characters are rejected."""
        with pytest.raises(ValueError):
            ContentSecurityPolicy(script_src=[bad_token])

    def test_rejects_post_construction_mutation_in_to_header(self) -> None:
        """Test mutating directive list after init is still caught by to_header()."""
        csp = ContentSecurityPolicy(script_src=["'self'"])
        assert csp.script_src is not None
        csp.script_src.append("https://ok.com; evil-directive *")

        with pytest.raises(ValueError):
            csp.to_header()

    @pytest.mark.parametrize(
        "bad_value",
        [
            "https://example.com/report; default-src *",
            "https://example.com/report\r\nSet-Cookie: a=b",
            "https://example.com/report,foo",
            "https://example.com/report foo",
            "",
        ],
    )
    def test_rejects_injection_in_report_uri_and_report_to(self, bad_value: str) -> None:
        """Test report_uri and report_to reject injection characters."""
        with pytest.raises(ValueError):
            ContentSecurityPolicy(report_uri=bad_value)
        with pytest.raises(ValueError):
            ContentSecurityPolicy(report_to=bad_value)

    @pytest.mark.parametrize(
        "bad_nonce",
        [
            "",
            "abc' 'unsafe-inline",
            "abc; script-src *",
            "abc\r\nX-Evil: 1",
            "abc def",
            "abc,def",
        ],
    )
    def test_rejects_invalid_nonce(self, bad_nonce: str) -> None:
        """Test invalid nonces are rejected by with_nonce() and for_refast(nonce=...)."""
        csp = ContentSecurityPolicy()
        with pytest.raises(ValueError):
            csp.with_nonce(bad_nonce)
        with pytest.raises(ValueError):
            ContentSecurityPolicy.for_refast(nonce=bad_nonce)
