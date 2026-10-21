"""Generate an ES256 signing key for local Supabase auth.

python/security.py verifies Supabase JWTs as ES256 against the project's
JWKS, so local GoTrue must sign with an EC P-256 key instead of the legacy
HS256 secret. Writes infra/supabase/signing_keys.json (a JSON array of
private JWKs, the format `signing_keys_path` expects). Refuses to overwrite
an existing file: replacing the key invalidates every issued session.

    uv run --project python python scripts/gen_supabase_signing_key.py
"""
import base64
import json
import sys
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec

OUT = Path(__file__).resolve().parent.parent / "infra" / "supabase" / "signing_keys.json"


def _b64url_uint(n: int, length: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(length, "big")).rstrip(b"=").decode()


def main() -> int:
    if OUT.exists():
        print(f"{OUT} already exists; leaving it alone.")
        return 0

    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_numbers()
    pub = priv.public_numbers
    jwk = {
        "kty": "EC",
        "kid": str(uuid.uuid4()),
        "use": "sig",
        "key_ops": ["sign", "verify"],
        "alg": "ES256",
        "ext": True,
        "crv": "P-256",
        "x": _b64url_uint(pub.x, 32),
        "y": _b64url_uint(pub.y, 32),
        "d": _b64url_uint(priv.private_value, 32),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps([jwk], indent=2) + "\n")
    OUT.chmod(0o600)
    print(f"Wrote ES256 signing key to {OUT} (kid {jwk['kid']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
