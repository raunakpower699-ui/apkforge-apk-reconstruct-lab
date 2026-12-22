"""Signing information: v1 JAR signatures, and v2/v3 APK Signing Block detection."""
from __future__ import annotations

import hashlib
import struct
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed448, ed25519, rsa
from cryptography.hazmat.primitives.serialization import pkcs7

APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
SCHEME_IDS = {
    0x7109871A: "v2",
    0xF05368C0: "v3",
    0x1B93AD61: "v3.1",
    0x2146444E: "source-stamp",
    0x42726577: "verity-padding",
}
SIG_FILE_SUFFIXES = (".RSA", ".DSA", ".EC")


@dataclass
class CertificateInfo:
    source: str
    subject: str = ""
    issuer: str = ""
    serial: str = ""
    not_before: str = ""
    not_after: str = ""
    signature_algorithm: str = ""
    public_key_algorithm: str = ""
    public_key_bits: int | None = None
    sha256_fingerprint: str = ""
    sha1_fingerprint: str = ""
    is_self_signed: bool = False
    parse_error: str | None = None


@dataclass
class SigningInfo:
    schemes: list[str] = field(default_factory=list)
    signature_files: list[str] = field(default_factory=list)
    certificates: list[CertificateInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "schemes": self.schemes,
            "signature_files": self.signature_files,
            "certificates": [c.__dict__ for c in self.certificates],
            "warnings": self.warnings,
        }


def _cert_info(cert: x509.Certificate, source: str) -> CertificateInfo:
    try:
        pub = cert.public_key()
        if isinstance(pub, rsa.RSAPublicKey):
            algo, bits = "RSA", pub.key_size
        elif isinstance(pub, ec.EllipticCurvePublicKey):
            algo, bits = f"EC ({pub.curve.name})", pub.key_size
        elif isinstance(pub, ed25519.Ed25519PublicKey):
            algo, bits = "Ed25519", 256
        elif isinstance(pub, ed448.Ed448PublicKey):
            algo, bits = "Ed448", 456
        else:  # pragma: no cover - exotic key types
            algo, bits = type(pub).__name__, None
    except Exception:  # pragma: no cover
        algo, bits = "unknown", None
    try:
        sig_algo = cert.signature_algorithm_oid._name  # type: ignore[attr-defined]
    except Exception:
        sig_algo = str(cert.signature_algorithm_oid.dotted_string)
    return CertificateInfo(
        source=source,
        subject=cert.subject.rfc4514_string(),
        issuer=cert.issuer.rfc4514_string(),
        serial=format(cert.serial_number, "x"),
        not_before=cert.not_valid_before_utc.isoformat() if hasattr(cert, "not_valid_before_utc") else cert.not_valid_before.isoformat(),
        not_after=cert.not_valid_after_utc.isoformat() if hasattr(cert, "not_valid_after_utc") else cert.not_valid_after.isoformat(),
        signature_algorithm=sig_algo,
        public_key_algorithm=algo,
        public_key_bits=bits,
        sha256_fingerprint=cert.fingerprint(hashes.SHA256()).hex().upper(),
        sha1_fingerprint=cert.fingerprint(hashes.SHA1()).hex().upper(),
        is_self_signed=cert.subject == cert.issuer,
    )


def read_signing_info(apk_path: Path) -> SigningInfo:
    info = SigningInfo()
    try:
        zf = zipfile.ZipFile(apk_path)
    except zipfile.BadZipFile:
        info.warnings.append("APK container could not be opened for signature inspection.")
        return info
    with zf:
        names = zf.namelist()
        sig_files = [
            n for n in names
            if n.upper().startswith("META-INF/") and n.upper().endswith(SIG_FILE_SUFFIXES) and "/" not in n[9:]
        ]
        info.signature_files = sig_files
        if sig_files:
            info.schemes.append("v1")
        for name in sig_files:
            try:
                blob = zf.read(name)
            except Exception as exc:  # pragma: no cover
                info.warnings.append(f"{name}: {exc}")
                continue
            certs: list[x509.Certificate] = []
            try:
                certs = pkcs7.load_der_pkcs7_certificates(blob)
            except Exception:
                try:
                    certs = [x509.load_der_x509_certificate(blob)]
                except Exception:
                    info.warnings.append(f"{name}: signature block could not be decoded.")
            for cert in certs:
                info.certificates.append(_cert_info(cert, name))
    block_schemes = _read_signing_block(apk_path)
    for scheme in block_schemes:
        if scheme not in info.schemes:
            info.schemes.append(scheme)
    if not info.schemes:
        info.warnings.append("No v1 signature files and no APK Signing Block were found.")
    return info


def _read_signing_block(apk_path: Path) -> list[str]:
    """Locate the APK Signing Block that sits immediately before the central directory."""
    found: list[str] = []
    try:
        size = apk_path.stat().st_size
        if size < 32:
            return found
        with open(apk_path, "rb") as fh:
            fh.seek(max(0, size - 66_000))
            tail = fh.read()
            eocd = tail.rfind(b"PK\x05\x06")
            if eocd < 0 or eocd + 22 > len(tail):
                return found
            cd_size, cd_offset = struct.unpack_from("<II", tail, eocd + 12)
            block_end = cd_offset
            if block_end < 32:
                return found
            fh.seek(block_end - 24)
            footer = fh.read(24)
            if len(footer) < 24 or footer[8:] != APK_SIG_BLOCK_MAGIC:
                return found
            block_size_footer = struct.unpack_from("<Q", footer, 0)[0]
            start = block_end - block_size_footer - 8
            if start < 0:
                return found
            fh.seek(start)
            header = fh.read(8)
            if len(header) < 8:
                return found
            block_size_header = struct.unpack_from("<Q", header, 0)[0]
            if block_size_header != block_size_footer:
                return found
            pairs_blob = fh.read(block_size_footer - 24)
            pos = 0
            while pos + 12 <= len(pairs_blob):
                pair_len = struct.unpack_from("<Q", pairs_blob, pos)[0]
                if pair_len < 4 or pos + 8 + pair_len > len(pairs_blob):
                    break
                pair_id = struct.unpack_from("<I", pairs_blob, pos + 8)[0]
                found.append(SCHEME_IDS.get(pair_id, f"0x{pair_id:08x}"))
                pos += 8 + pair_len
    except OSError:
        return found
    return found


def certificate_validity_note(info: SigningInfo) -> str | None:
    now = datetime.now(timezone.utc)
    for cert in info.certificates:
        try:
            if cert.not_after:
                expiry = datetime.fromisoformat(cert.not_after)
                if expiry < now:
                    return f"Signing certificate expired on {expiry.date().isoformat()}."
        except ValueError:  # pragma: no cover
            continue
    return None


def cert_sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()
