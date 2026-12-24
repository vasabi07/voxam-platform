# 0009 - One Neo4j graph, isolated subgraphs, one schema for curated and uploaded content

- **Status:** Accepted
- **Date:** 2026-01 → 2026-05 (rules written down 2026-05)
- **Area:** data model, retrieval

## Context
Three kinds of content live in Neo4j: hand-curated CLAT passages (legal,
English, logical reasoning, quant, GK passages), the scraped CLAT
current-affairs feed, and user-uploaded documents. Every exam and chat path
needs one of them, and must never leak into another (one user's notes
showing up in someone else's chat; CLAT content in a user's RAG answer).

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| Separate databases per content kind | Strong isolation, but three sets of indexes, drivers and code paths, and no shared concept/mastery layer | Rejected |
| One graph, one schema, isolation by query | Shared indexes, mastery and QP code; isolation must be enforced in every query | **Chosen** |

## Decision
- **Same pedagogical schema** for curated CLAT and uploads:
  `Document → Chapter → Section → ContentBlock → Concept → Question`
  (`TEACHES`, `REQUIRES`, `TESTS`). One `ContentBlock` is one passage (CLAT)
  or one chunk (uploads). Questions link to their passage by property
  (`q.block_id = cb.block_id`), not an edge.
- **Different authoring, same shape:** CLAT concepts and prerequisite
  chains are hand-curated in JSON. Upload concepts are LLM-extracted, and
  **prerequisites (`REQUIRES`) and cross-document `RELATED_TO` are never
  auto-generated** for uploads, because extraction over arbitrary documents
  hallucinates them.
- **Isolation by entry point:** user-scoped queries start at
  `(User)-[:UPLOADED]->(Document)`. CLAT docs are `system_document = true`
  with no `UPLOADED` edge, so they can't appear in user retrieval. GK uses its
  own `GK*` labels.
- The student layer (`HAS_MASTERY`, `ATTEMPTED`) sits on the same `Concept`
  and `Question` nodes, so mastery works the same for both products.

## Consequences
- Every new query must start from the right anchor. This was missed in
  places and fixed: `/topics` and `/create-lp` (`7d6ce98`), and the
  Text2Cypher gate (`a8690c0`). An open recall issue remains: the vector
  index is shared, and search post-filters to the user's blocks (review A8 #1).
- Curated batches must use globally unique passage ids. English, LR and quant
  batches reset ids per batch, so ingesting batch 2 overwrote batch 1
  until `block_id` was namespaced by batch (patched 2026-05-15).
- Needs indexes on the join properties (`ContentBlock.block_id`, added in `153c335`).

## Evidence
`CLAUDE.md` (Knowledge Base / RAG architecture), `python/retrieval.py`
(`RETRIEVAL_QUERY`), `python/scripts/clat_*_content_generator.py`,
`python/ingestion_workflow.py` (`_extract_concepts`), `python/scripts/setup_neo4j_indexes.py`.
