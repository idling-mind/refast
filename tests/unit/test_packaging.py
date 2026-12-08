"""Unit tests for Refast packaging, Hatch build hook, and frontend build configuration."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure project root is importable for hatch_build
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from hatch_build import FrontendBuildHook  # noqa: E402


def _make_hook(tmp_path: Path, target_name: str = "wheel") -> FrontendBuildHook:
    """Create a FrontendBuildHook instance rooted at *tmp_path*."""
    app = MagicMock()
    return FrontendBuildHook(
        root=str(tmp_path),
        config={},
        build_config={},
        metadata={},
        directory=str(tmp_path / "dist"),
        target_name=target_name,
        app=app,
    )


def _populate_static_dir(static_dir: Path, *, include_manifest: bool = True) -> list[str]:
    """Create sample compiled frontend artifacts in *static_dir*."""
    static_dir.mkdir(parents=True, exist_ok=True)
    (static_dir / "__init__.py").write_text("", encoding="utf-8")
    (static_dir / "__pycache__").mkdir(exist_ok=True)
    (static_dir / "ignored.d.ts").write_text("export {};", encoding="utf-8")

    expected_files = [
        "refast-charts-abc123.js",
        "refast-charts-abc123.js.br",
        "refast-charts-abc123.js.gz",
        "refast-client-core.js",
        "refast-client.css",
        "refast-client.css.br",
        "refast-client.css.gz",
        "refast-client.js",
    ]
    if include_manifest:
        expected_files.insert(0, "manifest.json")

    for name in expected_files:
        content = "{}" if name.endswith(".json") else "/* asset */"
        (static_dir / name).write_text(content, encoding="utf-8")

    return sorted(expected_files)


class TestRegisterStaticArtifacts:
    """Tests for FrontendBuildHook._register_static_artifacts."""

    def test_registers_all_asset_types_and_excludes_non_assets(self, tmp_path: Path):
        hook = _make_hook(tmp_path)
        static_dir = tmp_path / "src" / "refast" / "static"
        expected = _populate_static_dir(static_dir)

        build_data: dict = {}
        registered = hook._register_static_artifacts(build_data)

        expected_paths = [f"src/refast/static/{name}" for name in expected]
        assert registered == expected_paths
        assert build_data["artifacts"] == expected_paths
        assert "src/refast/static/__init__.py" not in build_data["artifacts"]
        assert "src/refast/static/ignored.d.ts" not in build_data["artifacts"]

    def test_deduplicates_existing_artifacts(self, tmp_path: Path):
        hook = _make_hook(tmp_path)
        static_dir = tmp_path / "src" / "refast" / "static"
        _populate_static_dir(static_dir)

        build_data = {
            "artifacts": [
                "src/refast/static/refast-client.js",
                "src/refast/static/manifest.json",
            ]
        }
        hook._register_static_artifacts(build_data)

        assert build_data["artifacts"].count("src/refast/static/refast-client.js") == 1
        assert build_data["artifacts"].count("src/refast/static/manifest.json") == 1
        assert "src/refast/static/refast-charts-abc123.js" in build_data["artifacts"]

    def test_missing_static_dir_returns_empty(self, tmp_path: Path):
        hook = _make_hook(tmp_path)
        build_data: dict = {"artifacts": []}

        assert hook._register_static_artifacts(build_data) == []
        assert build_data["artifacts"] == []


class TestAssetsExist:
    """Tests for FrontendBuildHook._assets_exist."""

    def test_requires_manifest_json_and_entries(self, tmp_path: Path):
        hook = _make_hook(tmp_path)
        static_dir = tmp_path / "src" / "refast" / "static"

        _populate_static_dir(static_dir, include_manifest=False)
        assert hook._assets_exist() is False

        (static_dir / "manifest.json").write_text("{}", encoding="utf-8")
        assert hook._assets_exist() is True


class TestFrontendBuildHookInitialize:
    """Tests for all return paths in FrontendBuildHook.initialize."""

    def test_skip_env_var_still_registers_static_artifacts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        frontend_dir = tmp_path / "src" / "refast-client"
        frontend_dir.mkdir(parents=True)
        static_dir = tmp_path / "src" / "refast" / "static"
        expected = _populate_static_dir(static_dir)

        monkeypatch.setenv("REFAST_SKIP_FRONTEND_BUILD", "1")
        monkeypatch.delenv("REFAST_FORCE_FRONTEND_BUILD", raising=False)

        with patch.object(hook, "_run") as mock_run:
            build_data: dict = {"artifacts": []}
            hook.initialize("standard", build_data)

        mock_run.assert_not_called()
        assert build_data["artifacts"] == [f"src/refast/static/{name}" for name in expected]

    def test_skip_env_var_warns_when_assets_missing_for_non_editable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        monkeypatch.setenv("REFAST_SKIP_FRONTEND_BUILD", "1")

        build_data: dict = {"artifacts": []}
        hook.initialize("standard", build_data)

        hook.app.display_warning.assert_called_once()
        assert "manifest.json" in hook.app.display_warning.call_args[0][0]

    def test_editable_install_skips_rebuild_when_assets_exist(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        frontend_dir = tmp_path / "src" / "refast-client"
        frontend_dir.mkdir(parents=True)
        static_dir = tmp_path / "src" / "refast" / "static"
        expected = _populate_static_dir(static_dir)

        monkeypatch.delenv("REFAST_SKIP_FRONTEND_BUILD", raising=False)
        monkeypatch.delenv("REFAST_FORCE_FRONTEND_BUILD", raising=False)

        with patch.object(hook, "_run") as mock_run:
            build_data: dict = {"artifacts": []}
            hook.initialize("editable", build_data)

        mock_run.assert_not_called()
        assert build_data["artifacts"] == [f"src/refast/static/{name}" for name in expected]

    def test_editable_install_rebuilds_when_force_env_var_set(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        frontend_dir = tmp_path / "src" / "refast-client"
        frontend_dir.mkdir(parents=True)
        (frontend_dir / "package-lock.json").write_text("{}", encoding="utf-8")
        dist_dir = frontend_dir / "dist"
        dist_dir.mkdir()
        (dist_dir / ".vite").mkdir()
        (dist_dir / ".vite" / "manifest.json").write_text("{}", encoding="utf-8")
        (dist_dir / "refast-client.js").write_text("// js", encoding="utf-8")
        (dist_dir / "refast-client-core.js").write_text("// core", encoding="utf-8")
        (dist_dir / "refast-client.css").write_text("/* css */", encoding="utf-8")

        static_dir = tmp_path / "src" / "refast" / "static"
        _populate_static_dir(static_dir)

        monkeypatch.delenv("REFAST_SKIP_FRONTEND_BUILD", raising=False)
        monkeypatch.setenv("REFAST_FORCE_FRONTEND_BUILD", "1")

        with (
            patch.object(hook, "_node_available", return_value=True),
            patch.object(hook, "_run") as mock_run,
        ):
            build_data: dict = {"artifacts": []}
            hook.initialize("editable", build_data)

        assert mock_run.call_count == 2
        assert mock_run.call_args_list[0][0][0] == ["npm", "ci"]
        assert mock_run.call_args_list[1][0][0] == ["npm", "run", "build"]
        assert "src/refast/static/manifest.json" in build_data["artifacts"]

    def test_missing_frontend_source_still_registers_static_artifacts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        static_dir = tmp_path / "src" / "refast" / "static"
        expected = _populate_static_dir(static_dir)

        monkeypatch.delenv("REFAST_SKIP_FRONTEND_BUILD", raising=False)
        monkeypatch.delenv("REFAST_FORCE_FRONTEND_BUILD", raising=False)

        build_data: dict = {"artifacts": []}
        hook.initialize("standard", build_data)

        assert build_data["artifacts"] == [f"src/refast/static/{name}" for name in expected]

    def test_missing_node_uses_prebuilt_assets_and_registers_artifacts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        frontend_dir = tmp_path / "src" / "refast-client"
        frontend_dir.mkdir(parents=True)
        static_dir = tmp_path / "src" / "refast" / "static"
        expected = _populate_static_dir(static_dir)

        monkeypatch.delenv("REFAST_SKIP_FRONTEND_BUILD", raising=False)
        monkeypatch.delenv("REFAST_FORCE_FRONTEND_BUILD", raising=False)

        with patch.object(hook, "_node_available", return_value=False):
            build_data: dict = {"artifacts": []}
            hook.initialize("standard", build_data)

        assert build_data["artifacts"] == [f"src/refast/static/{name}" for name in expected]

    def test_missing_node_and_missing_assets_raises(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hook = _make_hook(tmp_path)
        frontend_dir = tmp_path / "src" / "refast-client"
        frontend_dir.mkdir(parents=True)

        monkeypatch.delenv("REFAST_SKIP_FRONTEND_BUILD", raising=False)

        with patch.object(hook, "_node_available", return_value=False):
            with pytest.raises(RuntimeError, match="Node.js is required"):
                hook.initialize("standard", {"artifacts": []})

    def test_node_available_checks_nonzero_exit_code(self, tmp_path: Path):
        hook = _make_hook(tmp_path)
        failed = MagicMock(returncode=1)
        with patch("hatch_build.subprocess.run", return_value=failed):
            assert hook._node_available() is False


class TestPackagingConfigs:
    """Verify pyproject.toml, package.json, vite.config.ts, and ESLint config."""

    def test_pyproject_wheel_and_sdist_artifacts_include_chunks_and_manifest(self):
        pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

        deps = pyproject["project"]["dependencies"]
        assert "nh3>=0.2.18" in deps

        expected_globs = [
            "src/refast/static/*.js",
            "src/refast/static/*.css",
            "src/refast/static/*.json",
            "src/refast/static/*.gz",
            "src/refast/static/*.br",
        ]
        wheel_artifacts = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["artifacts"]
        sdist_artifacts = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["artifacts"]

        for pattern in expected_globs:
            assert pattern in wheel_artifacts
            assert pattern in sdist_artifacts

        sdist_exclude = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["exclude"]
        assert "src/refast-client/dist/" in sdist_exclude
        assert "src/refast-client/src/**/__tests__/" in sdist_exclude
        assert "src/refast-client/src/**/test/" in sdist_exclude
        assert "src/refast-client/node_modules/" in sdist_exclude
        assert "src/refast-client/coverage/" in sdist_exclude

    def test_frontend_package_json_and_vite_config(self):
        pkg = json.loads(
            (PROJECT_ROOT / "src" / "refast-client" / "package.json").read_text(encoding="utf-8")
        )
        scripts = pkg["scripts"]
        assert scripts["test:run"] == "vitest run"
        assert "ANALYZE=true" not in scripts["build:analyze"]
        assert "--mode analyze" in scripts["build:analyze"]

        vite_cfg = (PROJECT_ROOT / "src" / "refast-client" / "vite.config.ts").read_text(
            encoding="utf-8"
        )
        assert "'/shadcn/navigation'" not in vite_cfg
        assert "'/shadcn/overlay'" not in vite_cfg
        assert "'/shadcn/controls'" not in vite_cfg
        assert "mode === 'analyze'" in vite_cfg

        assert (PROJECT_ROOT / "src" / "refast-client" / ".eslintrc.cjs").is_file()
