"""A self-signed certificate for this laptop, made with the standard library only.

Phones only share their motion sensors (tilt, gyro) with secure https pages, so Erepad
also serves its phone page over https. Each install makes its own key and certificate
(ECDSA P-256), kept in %LOCALAPPDATA%\\Erepad\\tls. Nobody else has the key.

Because no public authority signed it, the phone browser warns once ("not private");
the player accepts that for their own laptop.
"""
import base64
import datetime
import hashlib
import ipaddress
import os
import secrets
from pathlib import Path

# ---- NIST P-256 curve
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p1 == p2:
        lam = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def _mul(k, pt=G):
    out = None
    while k:
        if k & 1:
            out = _add(out, pt)
        pt = _add(pt, pt)
        k >>= 1
    return out


def _sign(d, msg):
    z = int.from_bytes(hashlib.sha256(msg).digest(), "big")
    while True:
        k = secrets.randbelow(N - 1) + 1
        r = _mul(k)[0] % N
        s = pow(k, -1, N) * (z + r * d) % N
        if r and s:
            return _seq(_int(r), _int(s))


# ---- tiny DER writer
def _len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _tlv(tag, body):
    return bytes([tag]) + _len(len(body)) + body


def _seq(*parts):
    return _tlv(0x30, b"".join(parts))


def _int(v):
    return _tlv(0x02, v.to_bytes(v.bit_length() // 8 + 1, "big"))


def _oid(dotted):
    nums = [int(x) for x in dotted.split(".")]
    body = bytes([40 * nums[0] + nums[1]])
    for x in nums[2:]:
        enc = [x & 0x7F]
        x >>= 7
        while x:
            enc.append(0x80 | (x & 0x7F))
            x >>= 7
        body += bytes(reversed(enc))
    return _tlv(0x06, body)


def _bits(b):
    return _tlv(0x03, b"\x00" + b)


def _time(t):
    return _tlv(0x17, t.strftime("%y%m%d%H%M%SZ").encode())


EC_KEY, P256, ECDSA_SHA256 = "1.2.840.10045.2.1", "1.2.840.10045.3.1.7", "1.2.840.10045.4.3.2"


def _name(cn):
    return _seq(_tlv(0x31, _seq(_oid("2.5.4.3"), _tlv(0x0C, cn.encode()))))


def _ext(oid, value, critical=False):
    return _seq(_oid(oid), *([_tlv(0x01, b"\xff")] if critical else []), _tlv(0x04, value))


def make(ips, days=820):
    """Return (cert_pem, key_pem) for a new key, valid for localhost and the given IPs."""
    d = secrets.randbelow(N - 1) + 1
    qx, qy = _mul(d)
    pub = b"\x04" + qx.to_bytes(32, "big") + qy.to_bytes(32, "big")
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    alt = [_tlv(0x82, b"localhost")]
    for ip in ips:
        try:
            alt.append(_tlv(0x87, ipaddress.ip_address(ip).packed))
        except ValueError:
            pass
    name = _name("Erepad on this laptop")
    sig_alg = _seq(_oid(ECDSA_SHA256))
    tbs = _seq(
        _tlv(0xA0, _int(2)),                                   # X.509 v3
        _int(secrets.randbits(63) | 1),                        # serial
        sig_alg, name,
        _seq(_time(now - datetime.timedelta(days=1)), _time(now + datetime.timedelta(days=days))),
        name,
        _seq(_seq(_oid(EC_KEY), _oid(P256)), _bits(pub)),
        _tlv(0xA3, _seq(
            _ext("2.5.29.19", _seq(), critical=True),                    # not a CA
            _ext("2.5.29.15", _tlv(0x03, b"\x07\x80"), critical=True),   # digital signature
            _ext("2.5.29.37", _seq(_oid("1.3.6.1.5.5.7.3.1"))),          # server auth
            _ext("2.5.29.17", _seq(*alt)),                               # localhost + laptop IPs
        )),
    )
    cert = _seq(tbs, sig_alg, _bits(_sign(d, tbs)))
    key = _seq(_int(1), _tlv(0x04, d.to_bytes(32, "big")), _tlv(0xA0, _oid(P256)), _tlv(0xA1, _bits(pub)))
    return _pem("CERTIFICATE", cert), _pem("EC PRIVATE KEY", key)


def _pem(label, der):
    b64 = base64.b64encode(der).decode()
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return f"-----BEGIN {label}-----\n" + "\n".join(lines) + f"\n-----END {label}-----\n"


def folder():
    if os.environ.get("EREPAD_TLS_DIR"):
        base = os.environ["EREPAD_TLS_DIR"]
    elif os.environ.get("LOCALAPPDATA"):  # Windows
        base = Path(os.environ["LOCALAPPDATA"]) / "Erepad" / "tls"
    else:  # Linux
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "erepad" / "tls"
    return Path(base)


def ensure(ips):
    """Paths of this laptop's certificate and key, making them the first time (or when
    the old one is about to run out). The same certificate is reused afterwards, so a
    phone that accepted it once is not asked again."""
    f = folder()
    cert, key = f / "cert.pem", f / "key.pem"
    stamp = f / "made.txt"
    try:
        made = datetime.date.fromisoformat(stamp.read_text().strip())
        fresh = (datetime.date.today() - made).days < 790
    except (OSError, ValueError):
        fresh = False
    if not (fresh and cert.exists() and key.exists()):
        f.mkdir(parents=True, exist_ok=True)
        c, k = make(ips)
        key.write_text(k)
        cert.write_text(c)
        stamp.write_text(datetime.date.today().isoformat())
    return str(cert), str(key)
