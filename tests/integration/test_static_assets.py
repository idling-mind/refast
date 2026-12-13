"""Tests for static file serving and asset bundling."""

import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from refast import Context, RefastApp
from refast.assets import (
    _asset_version_cache,
    _client_css_cache,
    _manifest_cache,
    render_html_shell,
)
from refast.components import Text
from refast.router import STATIC_DIR


class TestStaticFileServing:
    """Test static file serving."""

    @pytest.fixture
    def ui_app(self):
        """Create a Refast app."""
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Text("Home")

        return ui

    @pytest.fixture
    def client(self, ui_app):
        """Create test client."""
        app = FastAPI()
        app.include_router(ui_app.router)
        return TestClient(app)

    def test_static_dir_exists(self):
        """Test that static directory exists."""
        assert STATIC_DIR.exists()
        assert STATIC_DIR.is_dir()

    def test_static_dir_has_init(self):
        """Test that static directory has __init__.py."""
        init_file = STATIC_DIR / "__init__.py"
        assert init_file.exists()

    def test_missing_static_file_returns_404(self, client):
        """Test that missing static files return 404."""
        response = client.get("/static/nonexistent.js")
        assert response.status_code == 404


class TestBuildScript:
    """Test build script functionality."""

    def test_build_script_exists(self):
        """Test that build script exists."""
        # tests/integration/test_static_assets.py -> go up 3 levels to get project root
        project_root = Path(__file__).parent.parent.parent
        build_script = project_root / "scripts" / "build.py"
        assert build_script.exists(), f"Expected {build_script} to exist"

    def test_build_script_is_valid_python(self):
        """Test that build script is valid Python."""
        project_root = Path(__file__).parent.parent.parent
        build_script = project_root / "scripts" / "build.py"

        with open(build_script) as f:
            content = f.read()

        # This will raise SyntaxError if invalid
        compile(content, str(build_script), "exec")

    def test_build_script_has_main(self):
        """Test that build script has main function."""
        project_root = Path(__file__).parent.parent.parent
        build_script = project_root / "scripts" / "build.py"

        with open(build_script) as f:
            content = f.read()

        assert "def main(" in content
        assert "if __name__" in content


class TestAssetShellRendering:
    """Test asset shell rendering in different client modes."""

    def setup_method(self):
        _manifest_cache.clear()
        _client_css_cache.clear()
        _asset_version_cache.clear()

    def test_render_shell_full_mode(self):
        """Test HTML shell in full mode loads refast-client.js."""
        app = RefastApp(client_mode="full")
        html = render_html_shell(app)
        if (STATIC_DIR / "refast-client.js").is_file():
            assert re.search(r'src="/static/refast-client\.js\?v=[0-9a-f]{12}"', html)
        else:
            assert 'src="/static/refast-client.js"' in html
        if (STATIC_DIR / "refast-client.css").is_file():
            assert re.search(r'href="/static/refast-client\.css\?v=[0-9a-f]{12}"', html)
        assert "refast-client-core.js" not in html

    def test_render_shell_core_mode(self):
        """Test HTML shell in core mode loads refast-client-core.js."""
        app = RefastApp(client_mode="core")
        html = render_html_shell(app)
        if (STATIC_DIR / "refast-client-core.js").is_file():
            assert re.search(r'src="/static/refast-client-core\.js\?v=[0-9a-f]{12}"', html)
        else:
            assert 'src="/static/refast-client-core.js"' in html
        assert "/static/refast-client.js" not in html

    def test_render_shell_appends_version_query_when_assets_exist(self, tmp_path):
        """Test HTML shell appends ?v=<hash> when entry JS/CSS files exist on disk."""
        (tmp_path / "refast-client.js").write_bytes(b"console.log('full');")
        (tmp_path / "refast-client-core.js").write_bytes(b"console.log('core');")
        (tmp_path / "refast-client.css").write_bytes(b"body { color: #000; }")

        with patch("refast.assets.STATIC_DIR", tmp_path):
            full_html = render_html_shell(
                RefastApp(client_mode="full", auto_discover_extensions=False)
            )
            core_html = render_html_shell(
                RefastApp(client_mode="core", auto_discover_extensions=False)
            )

        assert re.search(r'src="/static/refast-client\.js\?v=[0-9a-f]{12}"', full_html)
        assert re.search(r'href="/static/refast-client\.css\?v=[0-9a-f]{12}"', full_html)
        assert re.search(r'src="/static/refast-client-core\.js\?v=[0-9a-f]{12}"', core_html)

    def test_render_shell_omits_version_query_when_assets_missing(self, tmp_path):
        """Test HTML shell omits ?v= when running without prebuilt static files."""
        with patch("refast.assets.STATIC_DIR", tmp_path):
            full_html = render_html_shell(
                RefastApp(client_mode="full", auto_discover_extensions=False)
            )
            core_html = render_html_shell(
                RefastApp(client_mode="core", auto_discover_extensions=False)
            )

        assert 'src="/static/refast-client.js"' in full_html
        assert 'src="/static/refast-client-core.js"' in core_html
