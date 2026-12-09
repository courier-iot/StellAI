"""Opens an encrypted off-site copy of a StellAI backup (made by Settings → Backups → Off-site copy).

    python3 tools/decrypt_backup.py stellai-backup-2026-12-09_0300.zip.enc
        -> asks for the passphrase, writes stellai-backup-2026-12-09_0300.zip next to it

Needs Python 3.8+ and the cryptography package (pip install cryptography). Works on any computer: you only need the
copy and its passphrase. Restore the .zip from the StellAI window (Restore) or with stellai-restore.sh.
"""
import base64
import getpass
import hashlib
import json
import os
import struct
import sys

MAGIC = b"STELLAI-OFFSITE-1\n"


def decrypt(src, dest, passphrase):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    with open(src, "rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise SystemExit("that isn't a StellAI off-site copy")
        line = f.readline()
        h = json.loads(line)
        head = MAGIC + line
        key = hashlib.scrypt(passphrase.encode(), salt=base64.b64decode(h["salt"]), n=h["n"], r=h["r"], p=h["p"],
                             maxmem=128 * 1024 * 1024, dklen=32)
        aes, prefix = AESGCM(key), base64.b64decode(h["prefix"])
        with open(dest + ".part", "wb") as out:
            i, last = 0, False
            while not last:
                n = f.read(4)
                if len(n) < 4:
                    raise SystemExit("the copy is cut short")
                ct = f.read(struct.unpack(">I", n)[0])
                for flag in (0, 1):
                    try:
                        out.write(aes.decrypt(prefix + struct.pack(">Q", i), ct, head + struct.pack(">QB", i, flag)))
                        last = bool(flag)
                        break
                    except InvalidTag:
                        if flag:
                            os.remove(dest + ".part")
                            raise SystemExit("wrong passphrase, or the copy was changed")
                i += 1
    os.replace(dest + ".part", dest)


def main():
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".enc"):
        raise SystemExit(__doc__)
    src = sys.argv[1]
    dest = src[:-4]
    pw = os.environ.get("STELLAI_BACKUP_PASSPHRASE") or getpass.getpass("Passphrase: ")
    decrypt(src, dest, pw)
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
