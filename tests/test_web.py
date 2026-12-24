"""
tests/test_web.py — API endpoint tests for the optional web backend.
======================================================================
Uses FastAPI's built-in TestClient (which wraps httpx).

Isolation rule
--------------
``pytest.importorskip("fastapi")`` at the top of this module guarantees that
if the test suite is executed in an environment where the ``[web]`` extra has
NOT been installed, the entire module is silently skipped — the core CI/CD
pipeline (which only installs ``.[dev]``) continues to pass without changes.
"""

import pytest

pytest.importorskip("fastapi")   # skip entire module if [web] extra not installed

from pathlib import Path
from fastapi.testclient import TestClient

from web.server import app

client = TestClient(app, raise_server_exceptions=True)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PROFILES_DIR = Path(__file__).parent.parent / "profiles"


# ===========================================================================
# GET /api/profiles
# ===========================================================================

class TestGetProfiles:
    def test_returns_200(self):
        """Endpoint must respond with HTTP 200."""
        resp = client.get("/api/profiles")
        assert resp.status_code == 200

    def test_response_has_profiles_key(self):
        """Response JSON must contain a top-level 'profiles' list."""
        data = client.get("/api/profiles").json()
        assert "profiles" in data
        assert isinstance(data["profiles"], list)

    def test_builtin_profiles_present(self):
        """The photographic built-in profiles must be listed."""
        data = client.get("/api/profiles").json()
        names = {p["name"] for p in data["profiles"]}
        assert {"mvs", "arcade", "dvd"}.issubset(names)

    def test_profile_entries_have_required_fields(self):
        """Each profile entry must expose name, template_w, template_h."""
        data = client.get("/api/profiles").json()
        for p in data["profiles"]:
            assert "name"       in p
            assert "template_w" in p
            assert "template_h" in p
            assert isinstance(p["template_w"], int)
            assert isinstance(p["template_h"], int)

    def test_dimensions_within_oom_limit(self):
        """No profile may advertise a dimension > 8192px (Lei de Ferro)."""
        data = client.get("/api/profiles").json()
        for p in data["profiles"]:
            assert p["template_w"] <= 8192
            assert p["template_h"] <= 8192


# ===========================================================================
# POST /api/validate-path
# ===========================================================================

class TestValidatePath:
    def test_existing_directory_returns_valid_true(self, tmp_path):
        """A path that exists and is a directory must return valid=True."""
        resp = client.post("/api/validate-path", json={"path": str(tmp_path)})
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is True
        assert data["path"]  == str(tmp_path)

    def test_nonexistent_path_returns_valid_false(self):
        """A path that does not exist must return valid=False."""
        resp = client.post(
            "/api/validate-path",
            json={"path": "/this/path/does/not/exist/at/all"},
        )
        assert resp.status_code == 200
        assert resp.json()["valid"] is False

    def test_file_path_returns_valid_false(self, tmp_path):
        """A path to a file (not a directory) must return valid=False."""
        f = tmp_path / "file.txt"
        f.write_text("x")
        resp = client.post("/api/validate-path", json={"path": str(f)})
        assert resp.status_code == 200
        assert resp.json()["valid"] is False

    def test_empty_string_returns_valid_false(self):
        """An empty path string must return valid=False without raising."""
        resp = client.post("/api/validate-path", json={"path": ""})
        assert resp.status_code == 200
        assert resp.json()["valid"] is False

    def test_invalid_payload_returns_422(self):
        """Omitting the required 'path' field must return HTTP 422."""
        resp = client.post("/api/validate-path", json={})
        assert resp.status_code == 422


class TestTitleNames:
    def test_missing_names_list_is_rejected(self, tmp_path):
        resp = client.post("/api/render", json={
            "profile": "mvs", "covers_dir": str(tmp_path), "output_dir": str(tmp_path / "out"),
            "spine_title": True, "title_names": str(tmp_path / "missing.xml")})
        assert resp.status_code == 400
        assert "Names list not found" in resp.json()["detail"]


# ===========================================================================
# POST /api/check
# ===========================================================================

class TestCheck:
    def test_reports_lines(self, tmp_path):
        (tmp_path / "bad.png").write_bytes(b"not an image")
        resp = client.post("/api/check", json={"profile": "mvs", "covers_dir": str(tmp_path)})
        assert resp.status_code == 200
        assert resp.json()["clean"] is False
        assert "bad.png: unreadable" in resp.json()["lines"][0]

    def test_copies_the_small_covers(self, tmp_path):
        from wand.image import Image
        covers, dest = tmp_path / "in", tmp_path / "small"
        covers.mkdir()
        with Image(filename=str(Path(__file__).parent / "assets" / "cover.webp")) as img:
            img.resize(200, 280)
            img.save(filename=str(covers / "tiny.png"))

        def post(directory):
            return client.post("/api/check", json={
                "profile": "mvs", "covers_dir": str(covers), "copy_small": str(directory)})
        assert any("1 small cover(s) copied" in line for line in post(dest).json()["lines"])
        assert (dest / "tiny.png").is_file()
        assert post(covers / "small").status_code == 422

    def test_unknown_profile_and_missing_directory(self, tmp_path):
        def post(profile, directory):
            return client.post("/api/check", json={
                "profile": profile, "covers_dir": str(directory)}).status_code
        assert post("nope", tmp_path) == 404
        assert post("mvs", tmp_path / "missing") == 422


# ===========================================================================
# POST /api/test-cover
# ===========================================================================

class TestTestCover:
    def _post(self, covers, **extra):
        return client.post("/api/test-cover", json={
            "profile": "mvs", "covers_dir": str(covers), **extra})

    def test_returns_the_image_and_the_cover_name(self, tmp_path):
        import shutil
        from urllib.parse import unquote
        assets = Path(__file__).parent / "assets"
        shutil.copy(assets / "cover.webp", tmp_path / "Pokémon.webp")
        resp = self._post(tmp_path, cover="pok", output_format="png")
        assert resp.status_code == 200 and resp.headers["content-type"] == "image/png"
        assert resp.content.startswith(b"\x89PNG")
        assert unquote(resp.headers["x-cover"]) == "Pokémon.webp"
        assert [f.name for f in tmp_path.iterdir()] == ["Pokémon.webp"]

    def test_errors_are_explained(self, tmp_path):
        assert "No cover images" in self._post(tmp_path).json()["detail"]
        (tmp_path / "bad.png").write_bytes(b"not an image")
        assert self._post(tmp_path).status_code == 400
        assert "No cover matches" in self._post(tmp_path, cover="x").json()["detail"]
        assert self._post(tmp_path / "missing").status_code == 400


# ===========================================================================
# POST /api/render — input validation only (no actual rendering in unit tests)
# ===========================================================================

class TestRenderEndpoint:
    def test_unknown_profile_returns_400(self, tmp_path):
        """Requesting a non-existent profile must return HTTP 400."""
        resp = client.post("/api/render", json={
            "profile":     "nonexistent_profile_xyz",
            "covers_dir":  str(tmp_path),
            "output_dir":  str(tmp_path / "out"),
        })
        assert resp.status_code == 400
        assert resp.json()["status"] == "error"

    def test_missing_covers_dir_returns_400(self, tmp_path):
        """A covers_dir that does not exist must return HTTP 400."""
        resp = client.post("/api/render", json={
            "profile":    "mvs",
            "covers_dir": str(tmp_path / "does_not_exist"),
            "output_dir": str(tmp_path / "out"),
        })
        assert resp.status_code == 400
        assert resp.json()["status"] == "error"

    def test_valid_request_returns_started(self, tmp_path):
        """A valid request with an existing covers_dir must return status=started."""
        covers = tmp_path / "covers"
        covers.mkdir()
        resp = client.post("/api/render", json={
            "profile":    "mvs",
            "covers_dir": str(covers),
            "output_dir": str(tmp_path / "out"),
            "workers":    1,
            "dry_run":    True,   # prevent actual I/O in this unit test
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "started"

    def test_invalid_payload_returns_422(self):
        """Omitting required fields must return HTTP 422 (Pydantic validation)."""
        resp = client.post("/api/render", json={})
        assert resp.status_code == 422

    def test_rgb_matrix_non_neutral_returns_started(self, tmp_path):
        """rgb_matrix=[r,g,b] floats must be converted to the diagonal matrix
        string internally; the request must return status=started without raising
        AttributeError: 'tuple' object has no attribute 'split' in the worker.
        Regression test for BUG-01.
        """
        covers = tmp_path / "covers"
        covers.mkdir()
        resp = client.post("/api/render", json={
            "profile":    "mvs",
            "covers_dir": str(covers),
            "output_dir": str(tmp_path / "out"),
            "workers":    1,
            "dry_run":    True,
            "rgb_matrix": [1.1, 1.0, 0.9],
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "started"

    def test_rgb_matrix_neutral_returns_started(self, tmp_path):
        """rgb_matrix=[1.0,1.0,1.0] (neutral tint) must be accepted without error."""
        covers = tmp_path / "covers"
        covers.mkdir()
        resp = client.post("/api/render", json={
            "profile":    "mvs",
            "covers_dir": str(covers),
            "output_dir": str(tmp_path / "out"),
            "workers":    1,
            "dry_run":    True,
            "rgb_matrix": [1.0, 1.0, 1.0],
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "started"
