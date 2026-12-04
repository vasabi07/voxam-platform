"""Copy a whole Neo4j database (nodes, relationships, indexes, constraints) from one server to another over Bolt.

Why a script and not neo4j-admin: Aura Free has no snapshot export, so there is no .backup file to load. This reads
the source with plain Cypher in read-only sessions and writes the target in batches. It needs no APOC on either side,
and the target can be any Neo4j 5.x (Community is fine). The source is never written to.

Steps:
  1. Read the source schema (constraints and indexes) and counts.
  2. Copy nodes in batches, grouped by label set. Each copied node gets a temporary label `__Copy` and a property
     `__src` (the source elementId), with an index on it, so relationships can find their two ends quickly.
  3. Copy relationships in batches, grouped by type.
  4. Remove the temporary label, property and index.
  5. Recreate the constraints and indexes (vector, fulltext, range) and wait for them to come online.
  6. Verify: node count per label, relationship count per type, embeddings per vectorised label, and a vector search
     on both sides with the same query vector (top-5 overlap).

Usage (from python/):
  # source = NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD from .env
  # target = TARGET_NEO4J_URI / TARGET_NEO4J_USER / TARGET_NEO4J_PASSWORD (env or .env)
  uv run python scripts/copy_neo4j.py --dry-run          # counts and schema only, writes nothing
  uv run python scripts/copy_neo4j.py                    # refuses if the target already has nodes
  uv run python scripts/copy_neo4j.py --wipe-target      # deletes everything in the target first
  uv run python scripts/copy_neo4j.py --verify-only      # compare source and target, write nothing

On macOS, if Python rejects Aura's certificate ("self-signed certificate in certificate chain"), run with
SSL_CERT_FILE="$(uv run python -c 'import certifi; print(certifi.where())')".
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import defaultdict
from urllib.parse import urlparse

from dotenv import load_dotenv
from neo4j import READ_ACCESS, GraphDatabase

BATCH = 500
TMP_LABEL = "__Copy"
TMP_PROP = "__src"
TMP_INDEX = "__copy_src_idx"


def q(name: str) -> str:
    """Backtick-quote a label, type or property name for Cypher."""
    return "`" + name.replace("`", "``") + "`"


def connect(prefix: str):
    uri = os.environ.get(f"{prefix}NEO4J_URI")
    if not uri:
        sys.exit(f"{prefix}NEO4J_URI is not set")
    user = os.environ.get(f"{prefix}NEO4J_USER") or os.environ.get(f"{prefix}NEO4J_USERNAME") or "neo4j"
    password = os.environ.get(f"{prefix}NEO4J_PASSWORD")
    if not password:
        sys.exit(f"{prefix}NEO4J_PASSWORD is not set")
    driver = GraphDatabase.driver(uri, auth=(user, password))
    driver.verify_connectivity()
    return uri, driver


def host(uri: str) -> str:
    return urlparse(uri).hostname or uri


# ---------------------------------------------------------------- read side


def counts(session) -> tuple[dict, dict]:
    labels = {r["l"]: r["c"] for r in session.run(
        "MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS c")}
    rels = {r["t"]: r["c"] for r in session.run(
        "MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS c")}
    labels.pop(TMP_LABEL, None)
    return labels, rels


def read_schema(session) -> tuple[list, list]:
    constraints = [r.data() for r in session.run(
        "SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties, options RETURN *")]
    indexes = [r.data() for r in session.run(
        "SHOW INDEXES YIELD name, type, entityType, labelsOrTypes, properties, options, owningConstraint "
        "RETURN *")]
    # LOOKUP indexes exist by default; constraint-backed indexes come back with their constraint.
    indexes = [i for i in indexes if i["type"] != "LOOKUP" and not i["owningConstraint"]
               and i["name"] != TMP_INDEX]
    return constraints, indexes


def read_in_pages(session, query: str):
    """Yield records page by page, ordered by elementId so pages don't overlap."""
    skip = 0
    while True:
        rows = list(session.run(query + " SKIP $skip LIMIT $limit", skip=skip, limit=BATCH))
        if not rows:
            return
        yield rows
        skip += len(rows)


# ---------------------------------------------------------------- write side


def copy_nodes(src, dst) -> int:
    total = 0
    query = "MATCH (n) WITH n ORDER BY elementId(n) RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props"
    for rows in read_in_pages(src, query):
        groups: dict[tuple, list] = defaultdict(list)
        for r in rows:
            groups[tuple(sorted(r["labels"]))].append({"id": r["id"], "props": r["props"]})
        for labels, batch in groups.items():
            label_str = "".join(":" + q(l) for l in labels + (TMP_LABEL,))
            dst.execute_write(lambda tx: tx.run(
                f"UNWIND $rows AS row CREATE (n{label_str}) SET n = row.props, n.{TMP_PROP} = row.id",
                rows=batch).consume())
        total += len(rows)
        print(f"  nodes {total}", end="\r", flush=True)
    print()
    return total


def copy_rels(src, dst) -> int:
    total = 0
    query = ("MATCH (a)-[r]->(b) WITH a, r, b ORDER BY elementId(r) "
             "RETURN elementId(a) AS s, elementId(b) AS t, type(r) AS type, properties(r) AS props")
    for rows in read_in_pages(src, query):
        groups: dict[str, list] = defaultdict(list)
        for r in rows:
            groups[r["type"]].append({"s": r["s"], "t": r["t"], "props": r["props"]})
        for rtype, batch in groups.items():
            def write(tx, rtype=rtype, batch=batch):
                res = tx.run(
                    f"UNWIND $rows AS row "
                    f"MATCH (a:{TMP_LABEL} {{{TMP_PROP}: row.s}}), (b:{TMP_LABEL} {{{TMP_PROP}: row.t}}) "
                    f"CREATE (a)-[x:{q(rtype)}]->(b) SET x = row.props RETURN count(x) AS c",
                    rows=batch).single()["c"]
                if res != len(batch):
                    raise RuntimeError(f"{rtype}: wrote {res} of {len(batch)} relationships (missing end node)")
            dst.execute_write(write)
        total += len(rows)
        print(f"  relationships {total}", end="\r", flush=True)
    print()
    return total


def cleanup_tmp(dst) -> None:
    while True:
        n = dst.run(f"MATCH (n:{TMP_LABEL}) WITH n LIMIT 2000 "
                    f"REMOVE n:{TMP_LABEL}, n.{TMP_PROP} RETURN count(n) AS c").single()["c"]
        if n == 0:
            break
    dst.run(f"DROP INDEX {TMP_INDEX} IF EXISTS").consume()


def wipe(dst) -> None:
    print("wiping target ...")
    for c in dst.run("SHOW CONSTRAINTS YIELD name RETURN name").value():
        dst.run(f"DROP CONSTRAINT {q(c)}").consume()
    for i in dst.run("SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name").value():
        dst.run(f"DROP INDEX {q(i)} IF EXISTS").consume()
    while True:
        n = dst.run("MATCH (n) WITH n LIMIT 2000 DETACH DELETE n RETURN count(n) AS c").single()["c"]
        if n == 0:
            break


def config_map(d: dict) -> str:
    """Render an indexConfig dict as a Cypher map literal (backtick keys, they contain dots)."""
    parts = []
    for k, v in d.items():
        if isinstance(v, bool):
            val = "true" if v else "false"
        elif isinstance(v, (int, float)):
            val = repr(v)
        else:
            val = "'" + str(v).replace("'", "\\'") + "'"
        parts.append(f"{q(k)}: {val}")
    return "{" + ", ".join(parts) + "}"


def node_pattern(i: dict) -> tuple[str, str]:
    if i["entityType"] == "NODE":
        return f"(n:{q(i['labelsOrTypes'][0])})", "n"
    return f"()-[n:{q(i['labelsOrTypes'][0])}]-()", "n"


def create_schema(dst, constraints: list, indexes: list) -> list[str]:
    notes = []
    for c in constraints:
        pat, v = node_pattern(c)
        props = ", ".join(f"{v}.{q(p)}" for p in c["properties"])
        kind = {"UNIQUENESS": "IS UNIQUE", "NODE_PROPERTY_UNIQUENESS": "IS UNIQUE",
                "RELATIONSHIP_PROPERTY_UNIQUENESS": "IS UNIQUE",
                "NODE_PROPERTY_EXISTENCE": "IS NOT NULL", "RELATIONSHIP_PROPERTY_EXISTENCE": "IS NOT NULL",
                "NODE_KEY": "IS NODE KEY", "RELATIONSHIP_KEY": "IS RELATIONSHIP KEY"}.get(c["type"])
        if not kind:
            notes.append(f"skipped constraint {c['name']} (type {c['type']})")
            continue
        props = f"({props})" if len(c["properties"]) > 1 else props
        dst.run(f"CREATE CONSTRAINT {q(c['name'])} IF NOT EXISTS FOR {pat} REQUIRE {props} {kind}").consume()

    for i in indexes:
        pat, v = node_pattern(i)
        cfg = (i.get("options") or {}).get("indexConfig") or {}
        name = q(i["name"])
        if i["type"] == "RANGE":
            props = ", ".join(f"{v}.{q(p)}" for p in i["properties"])
            dst.run(f"CREATE INDEX {name} IF NOT EXISTS FOR {pat} ON ({props})").consume()
        elif i["type"] == "TEXT":
            dst.run(f"CREATE TEXT INDEX {name} IF NOT EXISTS FOR {pat} ON ({v}.{q(i['properties'][0])})").consume()
        elif i["type"] == "FULLTEXT":
            props = ", ".join(f"{v}.{q(p)}" for p in i["properties"])
            labels = "|".join(q(l) for l in i["labelsOrTypes"])
            fpat = f"(n:{labels})" if i["entityType"] == "NODE" else f"()-[n:{labels}]-()"
            dst.run(f"CREATE FULLTEXT INDEX {name} IF NOT EXISTS FOR {fpat} ON EACH [{props}] "
                    f"OPTIONS {{indexConfig: {config_map(cfg)}}}").consume()
        elif i["type"] == "VECTOR":
            prop = f"{v}.{q(i['properties'][0])}"
            # Try the source's exact settings, then without the newer ones an older target (e.g. 5.26 LTS)
            # rejects, then dimensions + similarity only.
            core = {k: cfg[k] for k in ("vector.dimensions", "vector.similarity_function") if k in cfg}
            no_qtype = {k: v_ for k, v_ in cfg.items() if k != "vector.quantization.type"}
            if "vector.quantization.type" in cfg:
                no_qtype["vector.quantization.enabled"] = True
            tuning = {k: v_ for k, v_ in no_qtype.items() if k != "vector.default_search_expansion_factor"}
            attempts = [cfg, no_qtype, tuning, core]
            last_err = None
            for used in attempts:
                try:
                    dst.run(f"CREATE VECTOR INDEX {name} IF NOT EXISTS FOR {pat} ON {prop} "
                            f"OPTIONS {{indexConfig: {config_map(used)}}}").consume()
                    break
                except Exception as e:
                    last_err = e
            else:
                raise last_err
            if used is not cfg:
                notes.append(f"{i['name']}: target rejected {sorted(set(cfg) - set(used))}; created with "
                             f"{config_map(used)}")
        else:
            notes.append(f"skipped index {i['name']} (type {i['type']})")
    dst.run("CALL db.awaitIndexes(600)").consume()
    return notes


# ---------------------------------------------------------------- verify


def verify(src, dst, indexes: list) -> bool:
    ok = True
    s_labels, s_rels = counts(src)
    d_labels, d_rels = counts(dst)
    print("\nlabel / type            source   target")
    for name in sorted(set(s_labels) | set(d_labels)):
        a, b = s_labels.get(name, 0), d_labels.get(name, 0)
        ok &= a == b
        print(f"  {name:<20} {a:>8} {b:>8}{'' if a == b else '   MISMATCH'}")
    for name in sorted(set(s_rels) | set(d_rels)):
        a, b = s_rels.get(name, 0), d_rels.get(name, 0)
        ok &= a == b
        print(f"  -[{name}]-{'':<{max(0, 15 - len(name))}} {a:>8} {b:>8}{'' if a == b else '   MISMATCH'}")

    left = dst.run(f"MATCH (n) WHERE n:{TMP_LABEL} OR n.{TMP_PROP} IS NOT NULL RETURN count(n) AS c").single()["c"]
    if left:
        ok = False
        print(f"  {left} nodes still carry the temporary copy label or property")

    states = {r["name"]: r["state"] for r in dst.run("SHOW INDEXES YIELD name, state RETURN *")}
    for i in indexes:
        if states.get(i["name"]) != "ONLINE":
            ok = False
            print(f"  index {i['name']} is {states.get(i['name'])}")

    for i in indexes:
        if i["type"] != "VECTOR" or i["entityType"] != "NODE":
            continue
        label, prop = i["labelsOrTypes"][0], i["properties"][0]
        a = src.run(f"MATCH (n:{q(label)}) WHERE n.{q(prop)} IS NOT NULL RETURN count(n) AS c").single()["c"]
        b = dst.run(f"MATCH (n:{q(label)}) WHERE n.{q(prop)} IS NOT NULL RETURN count(n) AS c").single()["c"]
        ok &= a == b
        print(f"  {label}.{prop} set on {a} / {b} nodes{'' if a == b else '   MISMATCH'}")
        probe = src.run(f"MATCH (n:{q(label)}) WHERE n.{q(prop)} IS NOT NULL "
                        f"RETURN n.{q(prop)} AS v ORDER BY elementId(n) LIMIT 1").single()
        if not probe:
            continue
        search = ("CALL db.index.vector.queryNodes($idx, 5, $v) YIELD node, score "
                  "RETURN properties(node) AS p ORDER BY score DESC")
        key = lambda p: str(sorted((k, str(v)[:60]) for k, v in p.items() if k != prop))  # noqa: E731
        top_s = [key(r["p"]) for r in src.run(search, idx=i["name"], v=probe["v"])]
        top_d = [key(r["p"]) for r in dst.run(search, idx=i["name"], v=probe["v"])]
        overlap = len(set(top_s) & set(top_d))
        same_first = bool(top_s and top_d and top_s[0] == top_d[0])
        print(f"  vector search {i['name']}: top-5 overlap {overlap}/5, same first hit: {same_first}")
        ok &= same_first
    return ok


# ---------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", default=".env")
    ap.add_argument("--dry-run", action="store_true", help="print counts and schema, write nothing")
    ap.add_argument("--wipe-target", action="store_true", help="delete everything in the target first")
    ap.add_argument("--verify-only", action="store_true", help="compare source and target, write nothing")
    args = ap.parse_args()
    load_dotenv(args.env_file)

    src_uri, src_driver = connect("")
    dst_uri, dst_driver = connect("TARGET_")
    if host(src_uri) == host(dst_uri) and urlparse(src_uri).port == urlparse(dst_uri).port:
        sys.exit("source and target are the same server; refusing")
    print(f"source {host(src_uri)}  ->  target {host(dst_uri)}")

    with src_driver.session(default_access_mode=READ_ACCESS) as src, dst_driver.session() as dst:
        version = src.run("CALL dbms.components() YIELD name, versions, edition WHERE name = 'Neo4j Kernel' RETURN versions[0] AS v, edition AS e").single()
        tversion = dst.run("CALL dbms.components() YIELD name, versions, edition WHERE name = 'Neo4j Kernel' RETURN versions[0] AS v, edition AS e").single()
        print(f"source Neo4j {version['v']} {version['e']}, target Neo4j {tversion['v']} {tversion['e']}")
        constraints, indexes = read_schema(src)
        s_labels, s_rels = counts(src)
        print(f"source: {sum(s_labels.values())} label entries, {sum(s_rels.values())} relationships, "
              f"{len(constraints)} constraints, {len(indexes)} indexes")

        if args.dry_run:
            for c in constraints:
                print(f"  constraint {c['name']}: {c['type']} {c['labelsOrTypes']} {c['properties']}")
            for i in indexes:
                print(f"  index {i['name']}: {i['type']} {i['labelsOrTypes']} {i['properties']}")
            return
        if args.verify_only:
            sys.exit(0 if verify(src, dst, indexes) else 1)

        existing = dst.run("MATCH (n) RETURN count(n) AS c").single()["c"]
        if existing and not args.wipe_target:
            sys.exit(f"target already has {existing} nodes; rerun with --wipe-target to replace them")
        if args.wipe_target:
            wipe(dst)

        t0 = time.time()
        dst.run(f"CREATE INDEX {TMP_INDEX} IF NOT EXISTS FOR (n:{TMP_LABEL}) ON (n.{TMP_PROP})").consume()
        dst.run("CALL db.awaitIndexes(120)").consume()
        print("copying nodes ...")
        n = copy_nodes(src, dst)
        print("copying relationships ...")
        r = copy_rels(src, dst)
        print("removing temporary copy markers ...")
        cleanup_tmp(dst)
        print("creating constraints and indexes ...")
        notes = create_schema(dst, constraints, indexes)
        for note in notes:
            print("  note:", note)
        print(f"copied {n} nodes and {r} relationships in {time.time() - t0:.0f} s")

        ok = verify(src, dst, indexes)
        print("\nVERIFIED: target matches source" if ok else "\nVERIFY FAILED: see MISMATCH lines above")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
