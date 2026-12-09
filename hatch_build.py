"""Custom hatch build hook that builds the React frontend and copies assets to the Python package.

This hook runs automatically during `uv build` / `hatch build` so that the
published wheel and sdist always contain the compiled frontend bundle
(refast-client.js + refast-client.css) without requiring a separate manual step.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class FrontendBuildHook(BuildHookInterface):
    """Build the React frontend and copy assets into src/refast/static/."""

    PLUGIN_NAME = "frontend"

    # ------------------------------------------------------------------ #
    # Paths
    # ------------------------------------------------------------------ #

    @property
    def _frontend_dir(self) -> Path:
        return Path(self.root) / "src" / "refast-client"

    @property
    def _static_dir(self) -> Path:
        return Path(self.root) / "src" / "refast" / "static"

    @property
    def _dist_dir(self) -> Path:
        return self._frontend_dir / "dist"

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def _run(self, cmd: list[str], *, cwd: Path | None = None) -> None:
        """Run a subprocess, raising on failure."""
        self.app.display_info(f"Running: {' '.join(cmd)}")
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            shell=sys.platform == "win32",
        )
        if result.returncode != 0:
            self.app.display_error(result.stdout)
            self.app.display_error(result.stderr)
            msg = f"Command failed with exit code {result.returncode}: {' '.join(cmd)}"
            raise RuntimeError(msg)

    def _node_available(self) -> bool:
        """Check whether node and npm are on PATH."""
        for binary in ("node", "npm"):
            try:
                result = subprocess.run(
                    [binary, "--version"],
                    capture_output=True,
                    shell=sys.platform == "win32",
                )
                if result.returncode != 0:
                    return False
            except FileNotFoundError:
                return False
        return True

    def _assets_exist(self) -> bool:
        """Return True if compiled entry JS, CSS, and manifest already exist in static/."""
        required = (
            "refast-client.js",
            "refast-client-core.js",
            "refast-client.css",
            "manifest.json",
        )
        return all((self._static_dir / name).is_file() for name in required)

    def _register_static_artifacts(self, build_data: dict) -> list[str]:
        """Scan static/ for compiled assets and append them to build_data['artifacts']."""
        if not self._static_dir.is_dir():
            return []

        artifacts = build_data.setdefault("artifacts", [])
        existing = set(artifacts)
        registered: list[str] = []
        valid_suffixes = (".js", ".css", ".json", ".gz", ".br")

        for item in sorted(self._static_dir.iterdir(), key=lambda p: p.name):
            if (
                item.is_file()
                and item.suffix in valid_suffixes
                and item.name != "__init__.py"
            ):
                rel_path = f"src/refast/static/{item.name}"
                if rel_path not in existing:
                    artifacts.append(rel_path)
                    existing.add(rel_path)
                registered.append(rel_path)

        return registered

    def _copy_assets(self) -> None:
        """Copy runtime assets (JS, CSS, manifest) from dist/ → static/."""
        self._static_dir.mkdir(parents=True, exist_ok=True)

        # Remove old generated assets (keep __init__.py and __pycache__)
        keep = {"__init__.py", "__pycache__"}
        for item in self._static_dir.iterdir():
            if item.name in keep:
                continue
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()

        # Copy JS, CSS bundles and the Vite manifest.
        # With ESM code-splitting there are multiple chunk files.
        copied: list[str] = []
        for item in self._dist_dir.iterdir():
            if item.suffix in (".js", ".css"):
                shutil.copy2(item, self._static_dir / item.name)
                copied.append(item.name)

        # Copy .vite/manifest.json → static/manifest.json
        manifest_src = self._dist_dir / ".vite" / "manifest.json"
        if manifest_src.is_file():
            shutil.copy2(manifest_src, self._static_dir / "manifest.json")
            copied.append("manifest.json")

        # Also copy any pre-compressed variants (.gz, .br)
        for item in self._dist_dir.iterdir():
            if item.suffix in (".gz", ".br"):
                shutil.copy2(item, self._static_dir / item.name)
                copied.append(item.name)

        self.app.display_info(f"Copied to static/: {', '.join(copied)}")

    # ------------------------------------------------------------------ #
    # Hook interface
    # ------------------------------------------------------------------ #

    def initialize(self, version: str, build_data: dict) -> None:
        """Run the frontend build before the Python package build."""
        truthy = ("1", "true", "yes")
        skip_build = os.environ.get("REFAST_SKIP_FRONTEND_BUILD", "").strip().lower() in truthy
        force_build = os.environ.get("REFAST_FORCE_FRONTEND_BUILD", "").strip().lower() in truthy

        # Allow opting out via environment variable (e.g. REFAST_SKIP_FRONTEND_BUILD=1)
        if skip_build:
            self.app.display_info("Skipping frontend build (REFAST_SKIP_FRONTEND_BUILD is set)")
            if version != "editable" and not self._assets_exist():
                self.app.display_warning(
                    "Pre-built frontend assets (including manifest.json) are missing in static/."
                )
            self._register_static_artifacts(build_data)
            return

        # For editable dev installs, reuse existing pre-built assets unless forced.
        if version == "editable" and self._assets_exist() and not force_build:
            self.app.display_info(
                "Editable install with existing pre-built assets – skipping frontend build"
            )
            self._register_static_artifacts(build_data)
            return

        # If the frontend source doesn't exist (e.g. sdist consumer), skip.
        if not self._frontend_dir.is_dir():
            self.app.display_warning(
                "Frontend source not found – skipping frontend build. "
                "Pre-built assets in static/ will be used if present."
            )
            if version != "editable" and not self._assets_exist():
                self.app.display_warning(
                    "Pre-built frontend assets (including manifest.json) are missing in static/."
                )
            self._register_static_artifacts(build_data)
            return

        # If Node.js is not available, fall back to pre-built assets.
        if not self._node_available():
            if self._assets_exist():
                self.app.display_warning(
                    "Node.js not found – using existing pre-built assets in static/"
                )
                self._register_static_artifacts(build_data)
                return
            msg = (
                "Node.js is required to build the frontend but was not found on PATH. "
                "Install Node.js >= 18 or set REFAST_SKIP_FRONTEND_BUILD=1 to skip."
            )
            raise RuntimeError(msg)

        # 1. npm ci (deterministic install from lockfile)
        lockfile = self._frontend_dir / "package-lock.json"
        install_cmd = "ci" if lockfile.exists() else "install"
        self._run(["npm", install_cmd], cwd=self._frontend_dir)

        # 2. npm run build
        self._run(["npm", "run", "build"], cwd=self._frontend_dir)

        # 3. Copy JS + CSS into static/
        if not self._dist_dir.is_dir():
            msg = f"Frontend build did not produce a dist/ directory at {self._dist_dir}"
            raise RuntimeError(msg)

        self._copy_assets()

        # Mark all generated files (chunks, manifest, compressed) as artifacts
        # so hatchling includes them even though they are .gitignored.
        self._register_static_artifacts(build_data)

    def clean(self, versions: list[str]) -> None:  # noqa: ARG002
        """Remove generated assets from static/."""
        keep = {"__init__.py", "__pycache__"}
        if self._static_dir.is_dir():
            for item in self._static_dir.iterdir():
                if item.name in keep:
                    continue
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            self.app.display_info("Cleaned static/ directory")
