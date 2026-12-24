"""Milestone 13: code must not bake in site-specific addresses."""

from pathlib import Path

import pytest

from app.application_settings import DEFAULT_IMAGE_ENDPOINT

REPO = Path(__file__).resolve().parent.parent

# Site-specific LAN addresses that must never appear as code defaults.
# (Tests may still use them as arbitrary round-trip payload values.)
FORBIDDEN_IN_APP_CODE = ["192.168.1.50"]


def test_image_endpoint_default_is_localhost():
    assert DEFAULT_IMAGE_ENDPOINT == "http://127.0.0.1:8189"


@pytest.mark.parametrize("needle", FORBIDDEN_IN_APP_CODE)
def test_no_site_ips_in_app_code(needle):
    offenders = []
    for source in sorted((REPO / "app").rglob("*.py")):
        if needle in source.read_text(encoding="utf-8"):
            offenders.append(str(source.relative_to(REPO)))
    for extra in (REPO / "run_web.py",):
        if extra.is_file() and needle in extra.read_text(encoding="utf-8"):
            offenders.append(extra.name)
    assert offenders == [], (
        f"site-specific address {needle!r} found in: {offenders}"
    )
