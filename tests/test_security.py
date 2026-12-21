"""Security headers, and templates that stay compatible with the policy."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import security, web
from app.main import app

TEMPLATES = Path(web.BASE_DIR) / "templates"


@pytest.mark.parametrize("path", ["/healthz", "/static/style.css", "/no-such-page"])
def test_every_response_has_the_security_headers(path):
    with TestClient(app) as client:
        response = client.get(path)
    for name, value in security.HEADERS.items():
        assert response.headers[name] == value


def test_policy_forbids_inline_code_and_other_sites():
    assert "'unsafe-inline'" not in security.CSP
    assert "'unsafe-eval'" not in security.CSP
    assert "http" not in security.CSP          # no other site is allowed
    assert "script-src 'self'" in security.CSP
    assert "frame-ancestors 'none'" in security.CSP


@pytest.mark.parametrize("template", sorted(TEMPLATES.glob("*.html")), ids=lambda p: p.name)
def test_templates_have_nothing_the_policy_would_block(template):
    """Inline scripts, inline styles and on... attributes would silently stop
    working in the browser, so fail here instead."""
    html = template.read_text(encoding="utf-8")
    html = re.sub(r"\{#.*?#\}", "", html, flags=re.S)       # ignore template comments
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "inline <script>"
    assert not re.search(r"<style\b", html), "inline <style>"
    assert not re.search(r"\sstyle\s*=", html), "style= attribute"
    assert not re.search(r"\son[a-z]+\s*=", html), "inline event handler"
    assert not re.search(r"""(src|href)=["']https?://""", html), "file from another site"


def test_static_version_follows_the_file_contents(tmp_path, monkeypatch):
    (tmp_path / "static").mkdir()
    css = tmp_path / "static" / "style.css"
    css.write_text("a { color: red; }")
    monkeypatch.setattr(web, "BASE_DIR", tmp_path)
    first = web.static_version()
    assert web.static_version() == first       # same files, same version
    css.write_text("a { color: blue; }")
    assert web.static_version() != first       # changed file, new version
