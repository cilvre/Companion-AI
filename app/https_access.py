"""Local-CA HTTPS certificates for LAN access.

Browsers only expose ``getUserMedia`` (microphone) in secure contexts,
so plain-HTTP LAN access can never offer voice features. This module
implements the mkcert pattern locally: a small root CA is generated
once, and a leaf certificate for the user's LAN addresses is signed by
it. A device that installs ``ca.pem`` into its trust store sees a
normal padlock (no warnings) and unlocks the microphone.

Files live under ``<data_home>/https/`` with owner-only permissions
for every private key. The CA private key never leaves this directory;
only the CA *certificate* (public) is offered for download.

The leaf cert validity is capped at 825 days because iOS refuses to
trust TLS server certificates issued with longer lifetimes.
"""

import datetime
import ipaddress
import json
import os
import re
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.paths import companion_data_home

# Reentrant: generate_server_cert() holds the lock and calls generate_ca().
_LOCK = threading.RLock()

CA_COMMON_NAME = "Companion AI LAN CA"
LEAF_COMMON_NAME = "Companion AI"
CA_VALIDITY_DAYS = 3650
LEAF_VALIDITY_DAYS = 825  # iOS trust limit

_HOST_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)"
    r"*[a-z]{2,63}$",
    re.IGNORECASE,
)


class HttpsAccessError(ValueError):
    """Raised for invalid hosts or unusable certificate state."""


def https_dir():
    return companion_data_home() / "https"


def ca_cert_path():
    return https_dir() / "ca.pem"


def ca_key_path():
    return https_dir() / "ca-key.pem"


def cert_path():
    return https_dir() / "cert.pem"


def key_path():
    return https_dir() / "key.pem"


def meta_path():
    return https_dir() / "cert-meta.json"


def _write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def _write_public(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def normalize_hosts(hosts):
    """Validate and dedupe host entries (IPs or hostnames).

    ``localhost`` and ``127.0.0.1`` are always included so the cert
    also works when the box browses itself by name.
    """

    if isinstance(hosts, str):
        hosts = hosts.replace(",", " ").split()

    cleaned = []
    for host in hosts or []:
        host = str(host).strip().lower()
        if not host or host in cleaned:
            continue
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not _HOST_RE.match(host):
                raise HttpsAccessError(
                    f"'{host}' is not a valid IP address or hostname"
                )
        cleaned.append(host)

    for always in ("localhost", "127.0.0.1"):
        if always not in cleaned:
            cleaned.append(always)
    return cleaned


def _san_for(hosts):
    names = []
    for host in hosts:
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            names.append(x509.DNSName(host))
    return x509.SubjectAlternativeName(names)


def generate_ca():
    """Create the root CA unless one already exists. Returns its path."""

    with _LOCK:
        if ca_cert_path().exists() and ca_key_path().exists():
            return ca_cert_path()

        key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)
        name = x509.Name(
            [x509.NameAttribute(NameOID.COMMON_NAME, CA_COMMON_NAME)]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=CA_VALIDITY_DAYS))
            .add_extension(
                x509.BasicConstraints(ca=True, path_length=0), critical=True
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=False,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(
                    key.public_key()
                ),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )

        _write_private(
            ca_key_path(),
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )
        _write_public(
            ca_cert_path(),
            cert.public_bytes(serialization.Encoding.PEM),
        )
        return ca_cert_path()


def generate_server_cert(hosts):
    """Issue (or reissue) the leaf certificate for ``hosts``.

    Returns the metadata dict that was persisted.
    """

    hosts = normalize_hosts(hosts)
    with _LOCK:
        generate_ca()

        ca_cert = x509.load_pem_x509_certificate(
            ca_cert_path().read_bytes()
        )
        ca_key = serialization.load_pem_private_key(
            ca_key_path().read_bytes(), password=None
        )

        key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(
                x509.Name(
                    [
                        x509.NameAttribute(
                            NameOID.COMMON_NAME, LEAF_COMMON_NAME
                        )
                    ]
                )
            )
            .issuer_name(ca_cert.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(
                now + datetime.timedelta(days=LEAF_VALIDITY_DAYS)
            )
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None),
                critical=True,
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=True,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.ExtendedKeyUsage(
                    [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]
                ),
                critical=False,
            )
            .add_extension(_san_for(hosts), critical=False)
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(
                    key.public_key()
                ),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    ca_cert.public_key()
                ),
                critical=False,
            )
            .sign(ca_key, hashes.SHA256())
        )

        _write_private(
            key_path(),
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )
        _write_public(
            cert_path(),
            cert.public_bytes(serialization.Encoding.PEM),
        )

        meta = {
            "hosts": hosts,
            "issued_at": now.isoformat(),
            "expires_at": (
                now + datetime.timedelta(days=LEAF_VALIDITY_DAYS)
            ).isoformat(),
        }
        meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta


def cert_hosts():
    if not meta_path().exists():
        return []
    try:
        return list(json.loads(meta_path().read_text(encoding="utf-8"))["hosts"])
    except (ValueError, KeyError):
        return []


def status():
    """Summarize certificate state for the System Setup card."""

    has_ca = ca_cert_path().exists() and ca_key_path().exists()
    has_cert = cert_path().exists() and key_path().exists()
    payload = {
        "has_ca": has_ca,
        "has_cert": has_cert,
        "hosts": cert_hosts() if has_cert else [],
    }
    if has_cert and meta_path().exists():
        try:
            payload["expires_at"] = json.loads(
                meta_path().read_text(encoding="utf-8")
            )["expires_at"]
        except (ValueError, KeyError):
            pass
    return payload


def ssl_file_paths():
    """Return (cert, key) paths when a usable leaf cert exists."""

    if cert_path().exists() and key_path().exists():
        return cert_path(), key_path()
    return None


# ---- live TLS hot-reload (issue #4) ------------------------------------
#
# uvicorn builds its ssl.SSLContext once at startup from the cert/key
# files. SSLContext.load_cert_chain() may be called again on a live
# context, so keeping a registry of the running uvicorn Config objects
# lets /api/https-access/generate swap the certificate in place: new
# TLS handshakes pick it up immediately and no web restart is needed.
# The HTTPS on<->off toggle still needs a restart (protocol change on
# the same port), but cert (re)generation and SAN changes do not.

_live_ssl_configs = []


def register_live_ssl_config(config):
    """Remember a running uvicorn Config for certificate hot-reload."""

    if config is not None:
        _live_ssl_configs.append(config)


def clear_live_ssl_configs():
    """Drop the registry (tests)."""

    _live_ssl_configs.clear()


def reload_live_cert():
    """Reload the leaf cert into every live TLS context.

    Returns the number of contexts reloaded. Configs that started as
    plain HTTP (``config.ssl is None``) are skipped: enabling HTTPS
    still requires a restart. A failed reload on one context never
    aborts the others; the caller can compare the count against the
    registered total to detect partial application.
    """

    paths = ssl_file_paths()
    if paths is None:
        return 0
    cert_file, key_file = paths
    reloaded = 0
    for config in list(_live_ssl_configs):
        context = getattr(config, "ssl", None)
        if context is None:
            continue
        try:
            context.load_cert_chain(str(cert_file), str(key_file))
            reloaded += 1
        except Exception:
            # Stale or unreadable material: keep serving the old cert
            # rather than dropping TLS on this listener.
            continue
    return reloaded


def revoke():
    """Delete all generated certificate material."""

    with _LOCK:
        for path in (
            ca_cert_path(),
            ca_key_path(),
            cert_path(),
            key_path(),
            meta_path(),
        ):
            try:
                path.unlink()
            except FileNotFoundError:
                pass


def ca_certificate_bytes():
    """Public CA certificate for device trust-store installation."""

    if not ca_cert_path().exists():
        raise HttpsAccessError("No certificate authority exists yet")
    return ca_cert_path().read_bytes()
