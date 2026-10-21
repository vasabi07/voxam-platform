"""Python half of scripts/bootstrap_local.sh. Run from the repo root:

    uv run --project python python scripts/bootstrap_local.py <command>

Commands (each is idempotent):
    set-env FILE KEY VALUE   set or replace KEY=VALUE in an env file
    demo-user                create the demo auth user, User row, CLAT + WORKSPACE grants
    clat-beta                seed the CLAT voice beta paper once; record its ids in python/.env
    content-status           print curated Question counts per CLAT section in Neo4j

Reads python/.env, so run `set-env` for the Supabase keys first.
"""
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY_ENV = ROOT / "python" / ".env"

DEMO_EMAIL = os.getenv("VOXAM_DEMO_EMAIL", "demo@voxam.local")
DEMO_PASSWORD = os.getenv("VOXAM_DEMO_PASSWORD", "voxam-demo-1234")

CLAT_DOC_IDS = {
    "legal_reasoning": "clat-ug-legal-reasoning",
    "english": "clat-ug-english",
    "logical_reasoning": "clat-ug-logical-reasoning",
    "quantitative": "clat-ug-quantitative-techniques",
    "current_affairs_gk": "clat-gk-passages",
}


def set_env(path: Path, key: str, value: str) -> None:
    """Replace `KEY=...` in place (keeping any trailing comment), or append."""
    text = path.read_text() if path.exists() else ""
    pattern = re.compile(rf"^{re.escape(key)}=[^\n#]*(\s*#.*)?$", re.M)
    if pattern.search(text):
        text = pattern.sub(lambda m: f"{key}={value}" + (f"  {m.group(1).strip()}" if m.group(1) else ""), text, count=1)
    else:
        text = text.rstrip("\n") + f"\n{key}={value}\n"
    path.write_text(text)


def _load_env() -> None:
    from dotenv import load_dotenv
    load_dotenv(PY_ENV, override=True)


def _supabase():
    from supabase import create_client
    return create_client(os.environ["NEXT_PUBLIC_SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def demo_user() -> str:
    _load_env()
    sb = _supabase()

    user_id = None
    try:
        res = sb.auth.admin.create_user({
            "email": DEMO_EMAIL,
            "password": DEMO_PASSWORD,
            "email_confirm": True,
            "user_metadata": {"full_name": "Demo Student"},
        })
        user_id = res.user.id
        print(f"Created auth user {DEMO_EMAIL}")
    except Exception as e:
        if "already" not in str(e).lower() and "registered" not in str(e).lower():
            raise
        for u in sb.auth.admin.list_users():
            if u.email == DEMO_EMAIL:
                user_id = u.id
                break
        print(f"Auth user {DEMO_EMAIL} already exists")
    if not user_id:
        raise RuntimeError(f"could not find or create {DEMO_EMAIL}")

    sb.table("User").upsert({
        "id": user_id, "email": DEMO_EMAIL, "name": "Demo Student", "region": "india",
        "createdAt": _now(), "updatedAt": _now(),
    }, on_conflict="id", ignore_duplicates=True).execute()

    # Generous local grants so the demo never hits a paywall. -1 chat = unlimited.
    for product in ("CLAT", "WORKSPACE"):
        sb.table("Entitlement").upsert({
            "id": f"demo-{product.lower()}-{user_id}",
            "userId": user_id,
            "product": product,
            "voiceMinutesGranted": 600,
            "pagesGranted": 500,
            "chatMessagesGranted": -1,
            "validUntil": None,
            "createdAt": _now(),
            "updatedAt": _now(),
        }, on_conflict="userId,product").execute()

    set_env(PY_ENV, "CLAT_BETA_ADMIN_USER_ID", user_id)
    print(f"Demo user ready: {DEMO_EMAIL} / {DEMO_PASSWORD} (id {user_id})")
    return user_id


def clat_beta() -> None:
    _load_env()
    if os.getenv("CLAT_BETA_QP_ID") and os.getenv("CLAT_BETA_DOC_ID"):
        print("CLAT beta paper already seeded; skipping")
        return
    if not os.getenv("CLAT_BETA_ADMIN_USER_ID"):
        raise RuntimeError("run `demo-user` first (CLAT_BETA_ADMIN_USER_ID is empty)")

    out = subprocess.run(
        ["uv", "run", "python", "scripts/seed_clat_beta.py"],
        cwd=ROOT / "python", capture_output=True, text=True, check=True,
    ).stdout
    print(out)
    ids = dict(re.findall(r"^\s+(CLAT_BETA_(?:QP|DOC)_ID)=(\S+)$", out, re.M))
    if set(ids) != {"CLAT_BETA_QP_ID", "CLAT_BETA_DOC_ID"}:
        raise RuntimeError("seed_clat_beta.py output did not include both ids")
    for k, v in ids.items():
        set_env(PY_ENV, k, v)
    print("Recorded CLAT_BETA_QP_ID and CLAT_BETA_DOC_ID in python/.env")


def content_status() -> None:
    _load_env()
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]))
    with driver.session() as s:
        for section, doc_id in CLAT_DOC_IDS.items():
            n = s.run("MATCH (q:Question) WHERE q.doc_id = $d RETURN count(q) AS n", d=doc_id).single()["n"]
            print(f"{section}={n}")
    driver.close()


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "set-env" and len(args) == 3:
        set_env(Path(args[0]), args[1], args[2])
    elif cmd == "demo-user":
        demo_user()
    elif cmd == "clat-beta":
        clat_beta()
    elif cmd == "content-status":
        content_status()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
