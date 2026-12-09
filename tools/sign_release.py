"""Signs a release's checksum list with the StellAI release key (Ed25519), for servers that only take signed updates.

    RELEASE_SIGNING_KEY=<base64 secret> python3 tools/sign_release.py stellai-server-files.sha256
        -> stellai-server-files.sha256.sig (base64 signature)

GitHub Actions runs this in build.yml when the repo has a RELEASE_SIGNING_KEY secret. The key is made by a server
(web chat: Settings → Security → Make a release key), which keeps only the public half. The signature code is the
hub's own (server/hub/02_crypto.py), so there is one copy of it.
"""
import base64
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def signer():
    text = open(os.path.join(HERE, "..", "server", "stellai_hub.py"), encoding="utf-8").read()
    start = text.index("# ---- release signatures")
    end = text.index("# ---- end release signatures", start)
    ns = {}
    exec(compile(text[start:end], "release-signatures", "exec"), ns)   # noqa: S102 - the repo's own code
    return ns


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    secret = os.environ.get("RELEASE_SIGNING_KEY", "").strip()
    if not secret:
        raise SystemExit("RELEASE_SIGNING_KEY isn't set")
    seed = base64.b64decode(secret)
    if len(seed) != 32:
        raise SystemExit("RELEASE_SIGNING_KEY isn't a release key (32 bytes of base64)")
    ns = signer()
    data = open(sys.argv[1], "rb").read()
    sig = ns["ed25519_sign"](seed, data)
    if not ns["ed25519_verify"](ns["ed25519_public"](seed), data, sig):
        raise SystemExit("the signature didn't check out")
    with open(sys.argv[1] + ".sig", "w") as f:
        f.write(base64.b64encode(sig).decode() + "\n")
    print(f"signed {sys.argv[1]} (public key {base64.b64encode(ns['ed25519_public'](seed)).decode()})")


if __name__ == "__main__":
    main()
