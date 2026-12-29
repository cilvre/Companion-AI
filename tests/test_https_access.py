"""Local-CA HTTPS certificate store + chooser routes.

The CA/leaf generation must produce a verifiable chain with correct
SANs and owner-only key permissions, and the /ca.pem download must be
reachable through the LAN gate without a session (devices fetch it
before trusting anything).
"""

import json
import pathlib
import subprocess

from cryptography import x509
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import https_access
from app.webapp.auth import install_token_auth


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))


def test_normalize_hosts_validates_and_dedupes():
    hosts = https_access.normalize_hosts("192.168.1.50, Box.local, 192.168.1.50")
    assert hosts == ["192.168.1.50", "box.local", "localhost", "127.0.0.1"]

    hosts = https_access.normalize_hosts(["box.lan"])
    assert hosts[0] == "box.lan"

    for bad in ("not a host!", "bad host", "1.2.3.999", "xn--!!"):
        try:
            https_access.normalize_hosts([bad])
        except https_access.HttpsAccessError:
            continue
        raise AssertionError(f"expected rejection of {bad!r}")


import shutil
import pytest
@pytest.mark.skipif(shutil.which("openssl") is None, reason="requires openssl on PATH")
def test_generate_chain_verifies_with_openssl(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)

    meta = https_access.generate_server_cert(["192.168.1.50", "box.lan"])
    assert meta["hosts"] == ["192.168.1.50", "box.lan", "localhost", "127.0.0.1"]

    ca = https_access.ca_cert_path()
    cert = https_access.cert_path()
    assert ca.exists() and cert.exists()

    result = subprocess.run(
        ["openssl", "verify", "-CAfile", str(ca), str(cert)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    leaf = x509.load_pem_x509_certificate(cert.read_bytes())
    san = leaf.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value
    import ipaddress

    assert x509.IPAddress(ipaddress.ip_address("192.168.1.50")) in san
    assert x509.DNSName("box.lan") in san
    assert x509.DNSName("localhost") in san

    # iOS refuses server certs valid beyond 825 days.
    import datetime

    lifetime = leaf.not_valid_after_utc - leaf.not_valid_before_utc
    assert lifetime.days <= 830


import os
@pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
def test_private_keys_are_owner_only(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    https_access.generate_server_cert(["192.168.1.50"])

    for path in (https_access.ca_key_path(), https_access.key_path()):
        assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_status_and_ssl_paths(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)

    assert https_access.status() == {
        "has_ca": False,
        "has_cert": False,
        "hosts": [],
    }
    assert https_access.ssl_file_paths() is None

    https_access.generate_server_cert(["192.168.1.50"])
    status = https_access.status()
    assert status["has_ca"] and status["has_cert"]
    assert "192.168.1.50" in status["hosts"]
    assert "expires_at" in status

    cert, key = https_access.ssl_file_paths()
    assert cert.exists() and key.exists()

    https_access.revoke()
    assert https_access.ssl_file_paths() is None
    assert not https_access.ca_cert_path().exists()


def test_regenerating_cert_reuses_ca(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    https_access.generate_server_cert(["192.168.1.50"])
    first_ca = https_access.ca_cert_path().read_bytes()

    https_access.generate_server_cert(["192.168.1.60"])
    assert https_access.ca_cert_path().read_bytes() == first_ca
    assert https_access.cert_hosts() == [
        "192.168.1.60",
        "localhost",
        "127.0.0.1",
    ]


def _mini_app():
    app = FastAPI()
    install_token_auth(app)

    @app.get("/ca.pem")
    async def _ca():
        data = https_access.ca_certificate_bytes()
        return __import__("fastapi").Response(
            content=data, media_type="application/x-x509-ca-cert"
        )

    @app.get("/secret")
    async def _secret():
        return {"ok": True}

    return app


def test_ca_download_is_exempt_from_lan_gate(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    from app import network_access

    monkeypatch.setattr(network_access, "_lan_enabled_provider", lambda: True)
    network_access.generate_token()

    https_access.generate_server_cert(["192.168.1.50"])
    client = TestClient(_mini_app(), client=("192.168.1.60", 50000))

    # Non-loopback without a session: gate blocks the app...
    assert client.get("/secret").status_code == 401
    # ...but the CA download stays reachable (devices need it first).
    response = client.get("/ca.pem")
    assert response.status_code == 200
    assert "BEGIN CERTIFICATE" in response.text


def test_ca_download_404_without_ca(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    client = TestClient(_mini_app())
    try:
        client.get("/ca.pem")
    except https_access.HttpsAccessError:
        pass  # mini route raises directly; chooser route maps to 404
    else:
        raise AssertionError("expected HttpsAccessError")


def test_ca_route_registered_before_asset_catchall():
    """FastAPI matches routes in registration order.

    The chooser has a /{asset} catch-all for creator static assets;
    if /ca.pem registers after it, the catch-all swallows the request
    and answers 404. Pin the ordering in the source.
    """

    source = (
        pathlib.Path(__file__).resolve().parent.parent
        / "app" / "webapp" / "chooser.py"
    ).read_text(encoding="utf-8")

    assert source.index('@app.get("/ca.pem")') < source.index(
        '"/{asset}"'
    )


def test_reload_live_cert_swaps_real_context(monkeypatch, tmp_path):
    """Issue #4: reload applies the generated leaf to a real SSLContext."""

    import ssl
    from types import SimpleNamespace

    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    https_access.clear_live_ssl_configs()
    try:
        https_access.generate_server_cert(["192.168.5.5"])

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        https_access.register_live_ssl_config(SimpleNamespace(ssl=context))
        # Plain-HTTP listener and None entries: skipped, never crash.
        https_access.register_live_ssl_config(SimpleNamespace(ssl=None))
        https_access.register_live_ssl_config(None)

        assert https_access.reload_live_cert() == 1

        # The generated leaf on disk carries the requested SAN, and
        # the reload call above applied it to the live context.
        import ipaddress
        from cryptography import x509

        loaded = x509.load_pem_x509_certificate(
            https_access.cert_path().read_bytes()
        )
        sans = loaded.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value
        assert (
            ipaddress.ip_address("192.168.5.5")
            in sans.get_values_for_type(x509.IPAddress)
        )
    finally:
        https_access.clear_live_ssl_configs()


def test_reload_live_cert_swaps_registered_contexts(monkeypatch, tmp_path):
    """Issue #4: a regenerated leaf is hot-swapped into live contexts."""

    import ssl

    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    https_access.clear_live_ssl_configs()
    try:
        https_access.generate_server_cert(["192.168.2.50"])

        class FakeConfig:
            def __init__(self, ssl_ctx):
                self.ssl = ssl_ctx

        calls = []

        class FakeCtx:
            def load_cert_chain(self, certfile, keyfile=None):
                calls.append((certfile, keyfile))

        https_access.register_live_ssl_config(FakeConfig(FakeCtx()))
        # Plain-HTTP listener: no TLS context, must be skipped.
        https_access.register_live_ssl_config(FakeConfig(None))
        # None guard (bootstrap tests pass fake configs).
        https_access.register_live_ssl_config(None)

        reloaded = https_access.reload_live_cert()

        assert reloaded == 1
        assert len(calls) == 1
        assert calls[0][0].endswith("cert.pem")
        assert calls[0][1].endswith("key.pem")
    finally:
        https_access.clear_live_ssl_configs()


def test_reload_live_cert_survives_failing_context(monkeypatch, tmp_path):
    """One broken listener must not abort the reload of the others."""

    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    https_access.clear_live_ssl_configs()
    try:
        https_access.generate_server_cert(["192.168.2.50"])

        class BadCtx:
            def load_cert_chain(self, certfile, keyfile=None):
                raise OSError("simulated failure")

        class GoodCtx:
            def __init__(self):
                self.done = False

            def load_cert_chain(self, certfile, keyfile=None):
                self.done = True

        good = GoodCtx()

        class FakeConfig:
            def __init__(self, ssl_ctx):
                self.ssl = ssl_ctx

        https_access.register_live_ssl_config(FakeConfig(BadCtx()))
        https_access.register_live_ssl_config(FakeConfig(good))

        assert https_access.reload_live_cert() == 1
        assert good.done
    finally:
        https_access.clear_live_ssl_configs()


def test_reload_without_cert_is_noop(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    https_access.clear_live_ssl_configs()
    try:
        assert https_access.reload_live_cert() == 0
    finally:
        https_access.clear_live_ssl_configs()
