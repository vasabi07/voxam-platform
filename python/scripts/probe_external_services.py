"""Smoke-ping every external service the backend needs. Run before a beta session."""

import os
import time
from pathlib import Path

from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)


def ok(name: str, t: float, extra: str = "") -> None:
    print(f"  OK    {name:18s} {t*1000:6.0f}ms {extra}")


def fail(name: str, e: Exception) -> None:
    print(f"  FAIL  {name:18s}        {type(e).__name__}: {str(e)[:160]}")


def main() -> None:
    print("=== External services probe ===\n")

    # Neo4j
    try:
        from neo4j import GraphDatabase

        uri = os.environ["NEO4J_URI"]
        d = GraphDatabase.driver(
            uri,
            auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
            connection_timeout=10,
        )
        t0 = time.time()
        with d.session() as s:
            r = s.run("RETURN 1 AS x").single()
            assert r["x"] == 1
        host = uri.split("@")[-1] if "@" in uri else uri.split("//")[-1]
        ok("Neo4j", time.time() - t0, f"host={host}")
        with d.session() as s:
            u_count = s.run("MATCH (u:User) RETURN count(u) AS c").single()["c"]
            d_count = s.run("MATCH (d:Document) RETURN count(d) AS c").single()["c"]
            cb_count = s.run("MATCH (cb:ContentBlock) RETURN count(cb) AS c").single()["c"]
            print(f"        users={u_count} documents={d_count} content_blocks={cb_count}")
        d.close()
    except Exception as e:
        fail("Neo4j", e)

    # Redis
    try:
        import redis

        r = redis.from_url(os.environ["REDIS_URI"], socket_connect_timeout=5)
        t0 = time.time()
        r.ping()
        ok("Redis", time.time() - t0)
        try:
            info = r.info("memory")
            print(f"        used_memory_human={info.get('used_memory_human','?')}")
        except Exception:
            pass
    except Exception as e:
        fail("Redis", e)

    # Postgres
    try:
        import psycopg2

        t0 = time.time()
        conn = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=10)
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
        ok("Postgres", time.time() - t0)
        try:
            cur.execute('SELECT count(*) FROM "Entitlement"')
            n = cur.fetchone()[0]
            print(f"        entitlement_rows={n}")
        except Exception as e:
            print(f"        entitlement query: {e}")
        cur.close()
        conn.close()
    except Exception as e:
        fail("Postgres", e)

    import requests

    # Supabase JWKS
    try:
        url = os.environ["SUPABASE_JWKS_URL"]
        t0 = time.time()
        r = requests.get(url, timeout=8)
        r.raise_for_status()
        keys = r.json().get("keys", [])
        ok("Supabase JWKS", time.time() - t0, f"keys={len(keys)}")
    except Exception as e:
        fail("Supabase JWKS", e)

    # OpenAI
    try:
        from openai import OpenAI

        c = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        t0 = time.time()
        list(c.models.list())
        ok("OpenAI", time.time() - t0)
    except Exception as e:
        fail("OpenAI", e)

    # DeepInfra
    try:
        t0 = time.time()
        r = requests.get(
            "https://api.deepinfra.com/v1/openai/models",
            headers={"Authorization": f"Bearer {os.environ['DEEPINFRA_API_KEY']}"},
            timeout=8,
        )
        r.raise_for_status()
        ok("DeepInfra", time.time() - t0)
    except Exception as e:
        fail("DeepInfra", e)

    # Mistral
    try:
        t0 = time.time()
        r = requests.get(
            "https://api.mistral.ai/v1/models",
            headers={"Authorization": f"Bearer {os.environ['MISTRAL_API_KEY']}"},
            timeout=8,
        )
        r.raise_for_status()
        ok("Mistral", time.time() - t0)
    except Exception as e:
        fail("Mistral", e)

    # Deepgram
    try:
        t0 = time.time()
        r = requests.get(
            "https://api.deepgram.com/v1/projects",
            headers={"Authorization": f"Token {os.environ['DEEPGRAM_API_KEY']}"},
            timeout=8,
        )
        r.raise_for_status()
        ok("Deepgram", time.time() - t0)
    except Exception as e:
        fail("Deepgram", e)

    # R2
    try:
        import boto3

        s3 = boto3.client(
            "s3",
            endpoint_url=os.environ["R2_ENDPOINT"],
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
        )
        bucket = os.environ["R2_PUBLIC_BUCKET"]
        t0 = time.time()
        s3.head_bucket(Bucket=bucket)
        ok("R2", time.time() - t0, f"bucket={bucket}")
    except Exception as e:
        fail("R2", e)

    print("\nDone.")


if __name__ == "__main__":
    main()
