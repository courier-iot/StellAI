# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Small, dependency-free cryptography (0.43) ---------------------------------------------------------------------
# Pure Python, so every install (Linux, Windows app, Proxmox) has it without extra packages:
#   ChaCha20-Poly1305 (RFC 8439): encrypts the server's stored secrets (mail and MCP passwords, sign-ins, voiceprints).
#   Ed25519 (RFC 8032): checks release signatures, and makes the key that signs them.
# Both are the RFCs' reference algorithms, checked against the RFCs' test vectors in tests/test_security.py. They are
# slow-ish (kilobytes, not gigabytes), which is fine for what they're used for here.
# ---- release signatures (the StellAI window loads this block from the installed hub: keep it self-contained) ----
import hashlib as _hashlib
import struct as _struct


def _chacha_block(key, counter, nonce):
    def rotl(v, c):
        return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))

    def qr(s, a, b, c, d):
        s[a] = (s[a] + s[b]) & 0xFFFFFFFF
        s[d] = rotl(s[d] ^ s[a], 16)
        s[c] = (s[c] + s[d]) & 0xFFFFFFFF
        s[b] = rotl(s[b] ^ s[c], 12)
        s[a] = (s[a] + s[b]) & 0xFFFFFFFF
        s[d] = rotl(s[d] ^ s[a], 8)
        s[c] = (s[c] + s[d]) & 0xFFFFFFFF
        s[b] = rotl(s[b] ^ s[c], 7)
    init = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574] + list(_struct.unpack("<8I", key)) + [counter] + \
        list(_struct.unpack("<3I", nonce))
    s = init[:]
    for _ in range(10):
        qr(s, 0, 4, 8, 12)
        qr(s, 1, 5, 9, 13)
        qr(s, 2, 6, 10, 14)
        qr(s, 3, 7, 11, 15)
        qr(s, 0, 5, 10, 15)
        qr(s, 1, 6, 11, 12)
        qr(s, 2, 7, 8, 13)
        qr(s, 3, 4, 9, 14)
    return _struct.pack("<16I", *[(x + y) & 0xFFFFFFFF for x, y in zip(s, init)])


def chacha20(key, counter, nonce, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        block = _chacha_block(key, counter + i // 64, nonce)
        out += bytes(a ^ b for a, b in zip(data[i:i + 64], block))
    return bytes(out)


def poly1305(key, msg):
    r = int.from_bytes(key[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b"\x01", "little")
        acc = (acc + n) * r % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _aead_mac(otk, aad, ct):
    pad = lambda b: b + b"\x00" * (-len(b) % 16)
    return poly1305(otk, pad(aad) + pad(ct) + _struct.pack("<QQ", len(aad), len(ct)))


def aead_encrypt(key, nonce, plaintext, aad=b""):
    otk = _chacha_block(key, 0, nonce)[:32]
    ct = chacha20(key, 1, nonce, plaintext)
    return ct + _aead_mac(otk, aad, ct)


def aead_decrypt(key, nonce, data, aad=b""):
    import hmac as _hmac
    ct, tag = data[:-16], data[-16:]
    otk = _chacha_block(key, 0, nonce)[:32]
    if not _hmac.compare_digest(_aead_mac(otk, aad, ct), tag):
        raise ValueError("wrong key, or the data was changed")
    return chacha20(key, 1, nonce, ct)


# Ed25519 (RFC 8032 §6, the reference Python, tidied)
_ED_P = 2 ** 255 - 19
_ED_L = 2 ** 252 + 27742317777372353535851937790883648493
_ED_D = -121665 * pow(121666, _ED_P - 2, _ED_P) % _ED_P
_ED_SQRT_M1 = pow(2, (_ED_P - 1) // 4, _ED_P)


def _ed_add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _ED_P
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _ED_P
    C = 2 * P[3] * Q[3] * _ED_D % _ED_P
    D = 2 * P[2] * Q[2] % _ED_P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _ED_P, G * H % _ED_P, F * G % _ED_P, E * H % _ED_P)


def _ed_mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _ed_add(Q, P)
        P = _ed_add(P, P)
        s >>= 1
    return Q


def _ed_equal(P, Q):
    return (P[0] * Q[2] - Q[0] * P[2]) % _ED_P == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _ED_P == 0


def _ed_recover_x(y, sign):
    if y >= _ED_P:
        return None
    x2 = (y * y - 1) * pow(_ED_D * y * y + 1, _ED_P - 2, _ED_P)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_ED_P + 3) // 8, _ED_P)
    if (x * x - x2) % _ED_P != 0:
        x = x * _ED_SQRT_M1 % _ED_P
    if (x * x - x2) % _ED_P != 0:
        return None
    if (x & 1) != sign:
        x = _ED_P - x
    return x


_ED_GY = 4 * pow(5, _ED_P - 2, _ED_P) % _ED_P
_ED_GX = _ed_recover_x(_ED_GY, 0)
_ED_G = (_ED_GX, _ED_GY, 1, _ED_GX * _ED_GY % _ED_P)


def _ed_compress(P):
    zinv = pow(P[2], _ED_P - 2, _ED_P)
    x, y = P[0] * zinv % _ED_P, P[1] * zinv % _ED_P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _ed_decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _ed_recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _ED_P)


def _ed_h(m):
    return int.from_bytes(_hashlib.sha512(m).digest(), "little")


def _ed_secret_expand(seed):
    h = _hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def ed25519_public(seed):
    a, _ = _ed_secret_expand(seed)
    return _ed_compress(_ed_mul(a, _ED_G))


def ed25519_sign(seed, msg):
    a, prefix = _ed_secret_expand(seed)
    A = _ed_compress(_ed_mul(a, _ED_G))
    r = _ed_h(prefix + msg) % _ED_L
    Rs = _ed_compress(_ed_mul(r, _ED_G))
    h = _ed_h(Rs + A + msg) % _ED_L
    return Rs + int.to_bytes((r + h * a) % _ED_L, 32, "little")


def ed25519_verify(public, msg, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    A = _ed_decompress(public)
    R = _ed_decompress(signature[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _ED_L:
        return False
    h = _ed_h(signature[:32] + public + msg) % _ED_L
    return _ed_equal(_ed_mul(s, _ED_G), _ed_add(R, _ed_mul(h, A)))


def release_signature_ok(public_b64, manifest, sig_text):
    """True when sig_text (base64) is the release key's signature of the checksum list."""
    import base64 as _b64
    try:
        return ed25519_verify(_b64.b64decode(public_b64), manifest, _b64.b64decode(sig_text.strip()))
    except (ValueError, TypeError):
        return False

# ---- end release signatures ----
