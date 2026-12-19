"""Chapter / section hierarchy and topic-sized content blocks."""
from typing import List, Dict
import os
import json
from ingest.clients import CEREBRAS_API_KEY, CEREBRAS_URL, DEEPINFRA_API_KEY, DEEPINFRA_URL, GROQ_API_KEY, GROQ_URL
from ingest.images import describe_image
from ingest.models import ContentBlock


# ============================================================
# LLM Hierarchy Creation
# ============================================================

def create_hierarchy_with_llm(
    chunks: List['ContentBlock'],
    model: str = "llama-3.3-70b"
) -> dict:
    """
    Use LLM to create chapter/section hierarchy from chunk content.
    Analyzes first lines and key content to determine document structure.

    Returns:
        {
            "chapters": [
                {
                    "title": "Chapter 1: ...",
                    "sections": [
                        {"title": "1.1 ...", "chunk_indices": [0, 1, 2]}
                    ]
                }
            ]
        }
    """
    import httpx

    print("🏗️  Creating hierarchy with LLM...")

    # Build informative input - first lines + key content hints
    chunk_summaries = []
    for i, chunk in enumerate(chunks):
        text = chunk.text_content if hasattr(chunk, 'text_content') else chunk.get('text', '')
        page = chunk.page_number if hasattr(chunk, 'page_number') else chunk.get('page_start', i+1)

        # Get first 3 meaningful lines for context
        lines = [l.strip() for l in text.split('\n') if l.strip() and len(l.strip()) > 10]
        preview = ' | '.join(lines[:3])[:200] if lines else "Empty chunk"

        chunk_summaries.append(f"Chunk {i} [Page {page}]: {preview}")

    prompt = f"""You are analyzing a document (textbook chapter, research paper, lecture notes, manual, article, etc.) to extract its FINE-GRAINED structure for retrieval.

DOCUMENT CHUNKS:
{chr(10).join(chunk_summaries)}

YOUR GOAL: Identify EVERY distinct subtopic the document discusses and emit each one as a separate "section" in the JSON output. Downstream we embed one block per section — the finer and more topic-pure each section is, the better retrieval works.

DETECT WHATEVER HEADING CONVENTION IS PRESENT:
Different docs use different markers. Use whichever the document actually uses; don't impose a convention that isn't there.

  • Decimal-numbered (textbooks, NCERT, IEEE): `6.1`, `6.1.1`, `6.1.2`, `6.2.1`...
  • Roman / alphabetic: `I.`, `II.A.`, `II.A.1.`, `(a)`, `(b)`
  • Named markers: `Chapter X`, `Section X`, `Part X`, `Unit X`, `Module X`, `Topic X`, `Lesson X`
  • Standard paper structure: `Abstract` / `1. Introduction` / `2. Methods` / `2.1 Dataset` / `3. Results` / `4. Discussion` / `References`
  • Bold / ALL-CAPS / isolated-line headings: a short line on its own, often followed by paragraphs (common in lecture notes, slides exported to PDF, web articles)
  • No headings at all: only when none of the above are visible — fall back to topic-shift detection (when chunk content clearly moves to a different concept/vocabulary, split there)

CRITICAL RULES:
1. **Emit one section per LEAF heading**, never the parent. If the doc has `6.1`, `6.1.1`, `6.1.2`, output `6.1.1` and `6.1.2` as separate sections (the intro paragraph under `6.1` itself becomes `"6.1 (Introduction)"` if it has any standalone content).
2. **Copy heading text verbatim** when it's visible in the chunks — preserve numbering, capitalization, spelling. Do NOT paraphrase or merge headings.
3. **Don't fabricate structure that isn't there**: if the doc is one chapter, output ONE chapter with many sections. Don't invent "Chapter 2" because the topic shifts.
4. **Use the document's actual top-level title** as the chapter title when present (e.g., "Chapter 6: Control and Coordination", or the paper's title). If the doc has no obvious top-level title, use `"Document"`.
5. **Preserve reading order**: chunk indices must be ascending within sections, and sections in document order.
6. **Aim for 5-15 sections per chapter** for any multi-page document. Fewer than 5 sections almost always means you under-detected — go back and look harder for subheadings.
7. Each chunk index (0 to {len(chunks)-1}) must appear exactly ONCE; section chunk_indices must be consecutive.

OUTPUT FORMAT — return ONLY valid JSON:

{{
  "chapters": [
    {{
      "title": "<top-level title from the doc, or 'Document' if none>",
      "sections": [
        {{"title": "<heading verbatim>", "chunk_indices": [0, 1]}},
        {{"title": "<heading verbatim>", "chunk_indices": [2]}}
      ]
    }}
  ]
}}

EXAMPLES OF CORRECT GRANULARITY:

Numbered textbook (NCERT, IEEE-style):
{{
  "chapters": [{{
    "title": "Chapter 6: Control and Coordination",
    "sections": [
      {{"title": "6.1 Animals — Nervous System (Introduction)", "chunk_indices": [0]}},
      {{"title": "6.1.1 What happens in Reflex Actions?", "chunk_indices": [1, 2]}},
      {{"title": "6.1.2 Human Brain", "chunk_indices": [3]}},
      {{"title": "6.2.1 Immediate response to stimulus", "chunk_indices": [4]}},
      {{"title": "6.3 Hormones in Animals", "chunk_indices": [5, 6]}}
    ]
  }}]
}}

Research paper:
{{
  "chapters": [{{
    "title": "Attention Is All You Need",
    "sections": [
      {{"title": "Abstract", "chunk_indices": [0]}},
      {{"title": "1. Introduction", "chunk_indices": [1]}},
      {{"title": "2. Background", "chunk_indices": [2]}},
      {{"title": "3.1 Encoder and Decoder Stacks", "chunk_indices": [3]}},
      {{"title": "3.2 Attention", "chunk_indices": [4, 5]}},
      {{"title": "4. Why Self-Attention", "chunk_indices": [6]}},
      {{"title": "5. Training", "chunk_indices": [7]}}
    ]
  }}]
}}

Unnumbered lecture notes (topic-shift detection — only when no headings exist):
{{
  "chapters": [{{
    "title": "Photosynthesis",
    "sections": [
      {{"title": "What is Photosynthesis", "chunk_indices": [0]}},
      {{"title": "Light-Dependent Reactions", "chunk_indices": [1, 2]}},
      {{"title": "Calvin Cycle", "chunk_indices": [3, 4]}},
      {{"title": "Factors Affecting Rate", "chunk_indices": [5]}}
    ]
  }}]
}}

IMPORTANT: Output ONLY the JSON, no explanation or markdown formatting."""

    try:
        # Hierarchy detection drives ALL downstream chunk grouping, embeddings,
        # retrieval and chat agent behavior — if it goofs, every query on this
        # doc is wrong. So we use OpenAI gpt-4.1-mini (paid, reliable, JSON-mode
        # support) as the primary, with cloud fallbacks if OPENAI_API_KEY isn't
        # set. Don't downgrade this back to llama-3.1-8b — it produces
        # hallucinated chapters and merged sections on textbook content.
        OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
        if OPENAI_API_KEY:
            api_url = "https://api.openai.com/v1/chat/completions"
            api_key = OPENAI_API_KEY
            model = "gpt-4.1-mini"
        elif CEREBRAS_API_KEY:
            api_url = CEREBRAS_URL
            api_key = CEREBRAS_API_KEY
            model = "qwen-3-235b-a22b-instruct-2507"
        elif GROQ_API_KEY:
            api_url = GROQ_URL
            api_key = GROQ_API_KEY
            model = "llama-3.3-70b-versatile"
        else:
            api_url = DEEPINFRA_URL
            api_key = DEEPINFRA_API_KEY
            model = "meta-llama/Llama-3.3-70B-Instruct"

        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a document structure analyzer. Output valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            "max_tokens": 2000,
            "temperature": 0,
        }
        # OpenAI supports JSON mode reliably; other providers vary so we only
        # ask for it when we know it's safe.
        if "openai.com" in api_url:
            body["response_format"] = {"type": "json_object"}

        response = httpx.post(
            api_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json=body,
            timeout=60.0  # OpenAI can be slower than Groq; budget accordingly
        )

        if response.status_code != 200:
            print(f"   ⚠️ LLM hierarchy error: {response.status_code}")
            return _fallback_hierarchy(chunks)

        result = response.json()
        text = result["choices"][0]["message"]["content"]

        # Parse JSON
        start = text.find('{')
        end = text.rfind('}') + 1
        if start != -1 and end > start:
            hierarchy = json.loads(text[start:end])

            # Validate structure
            if "chapters" in hierarchy and len(hierarchy["chapters"]) > 0:
                total_chunks = sum(
                    len(sec.get("chunk_indices", []))
                    for ch in hierarchy["chapters"]
                    for sec in ch.get("sections", [])
                )
                print(f"   ✅ Created hierarchy: {len(hierarchy['chapters'])} chapters, {total_chunks} chunks mapped")
                return hierarchy

        print("   ⚠️ Invalid hierarchy JSON, using fallback")
        return _fallback_hierarchy(chunks)

    except Exception as e:
        print(f"   ⚠️ Hierarchy creation failed: {e}")
        return _fallback_hierarchy(chunks)


def _fallback_hierarchy(chunks: List['ContentBlock']) -> dict:
    """
    Fallback: Create simple hierarchy based on page groupings.
    Groups every 3-5 chunks into a section.
    """
    print("   📋 Using fallback page-based hierarchy")

    sections = []
    chunk_count = len(chunks)
    chunks_per_section = max(2, min(5, chunk_count // 5))

    for i in range(0, chunk_count, chunks_per_section):
        end_idx = min(i + chunks_per_section, chunk_count)
        indices = list(range(i, end_idx))

        # Use first chunk's first line as section title
        first_line = chunks[i].text_content.split('\n')[0][:60] if chunks[i].text_content else f"Section {i//chunks_per_section + 1}"

        sections.append({
            "title": first_line,
            "chunk_indices": indices
        })

    return {
        "chapters": [{
            "title": "Document Content",
            "sections": sections
        }]
    }


def apply_hierarchy_to_chunks(
    chunks: List['ContentBlock'],
    hierarchy: dict
) -> List['ContentBlock']:
    """
    Apply hierarchy metadata to chunks.
    """
    for chapter in hierarchy.get("chapters", []):
        chapter_title = chapter.get("title", "Unknown Chapter")

        for section in chapter.get("sections", []):
            section_title = section.get("title", "Unknown Section")

            for idx in section.get("chunk_indices", []):
                if 0 <= idx < len(chunks):
                    chunks[idx].chapter_title = chapter_title
                    chunks[idx].section_title = section_title
                    chunks[idx].heading_level = 2  # Section level

    return chunks


def create_topic_content_blocks(
    raw_chunks: List[Dict],
    hierarchy: dict
) -> tuple:
    """
    Combine raw chunks into topic-level ContentBlocks based on LLM hierarchy.

    Each section in the hierarchy becomes a single ContentBlock with:
    - Combined text from all chunks in that section
    - Page range spanning all included chunks
    - Chapter/section metadata

    Args:
        raw_chunks: List of chunk dicts from chunk_pages() with keys:
                   text, index, page_start, page_end
        hierarchy: LLM-generated hierarchy with chapters/sections/chunk_indices

    Returns:
        Tuple of (content_blocks, metrics) where metrics is a dict with:
        - skipped_empty_blocks: int
        - orphan_chunks: int
    """
    content_blocks = []
    block_index = 0
    skipped_empty = 0
    all_assigned_indices = set()

    for chapter in hierarchy.get("chapters", []):
        chapter_title = chapter.get("title", "Unknown Chapter")

        for section in chapter.get("sections", []):
            section_title = section.get("title", "Unknown Section")
            chunk_indices = section.get("chunk_indices", [])

            if not chunk_indices:
                continue

            # Validate indices
            valid_indices = [i for i in chunk_indices if 0 <= i < len(raw_chunks)]
            if not valid_indices:
                print(f"   ⚠️  Section '{section_title}' skipped - all chunk indices out of bounds")
                continue

            all_assigned_indices.update(valid_indices)

            # Combine text from all chunks in this section
            section_texts = []
            page_starts = []
            page_ends = []

            for idx in valid_indices:
                chunk = raw_chunks[idx]
                section_texts.append(chunk["text"])
                page_starts.append(chunk.get("page_start", 1))
                page_ends.append(chunk.get("page_end", 1))

            # Create the topic-level ContentBlock
            block = ContentBlock()
            block.chunk_index = block_index
            block.text_content = "\n\n".join(section_texts)

            # Filter empty blocks before expensive downstream processing
            if not block.text_content or not block.text_content.strip():
                print(f"   ⚠️  Skipping empty block {block_index} (section: {section_title})")
                skipped_empty += 1
                block_index += 1
                continue

            block.combined_context = block.text_content  # Will be enriched later

            # Page range spans all included chunks
            block.page_start = min(page_starts)
            block.page_end = max(page_ends)
            block.page_number = block.page_start  # Primary page reference

            # Hierarchy metadata
            block.chapter_title = chapter_title
            block.section_title = section_title
            block.heading_level = 2  # Section level

            content_blocks.append(block)
            block_index += 1

    # Track orphan chunks (assigned by LLM but indices were invalid, or never referenced)
    orphan_indices = set(range(len(raw_chunks))) - all_assigned_indices
    if orphan_indices:
        print(f"   ⚠️  {len(orphan_indices)} orphan chunks not assigned to any section: {sorted(orphan_indices)}")

    if skipped_empty:
        print(f"   ⚠️  Filtered {skipped_empty} empty blocks before embedding/question generation")

    metrics = {
        "skipped_empty_blocks": skipped_empty,
        "orphan_chunks": len(orphan_indices),
    }

    print(f"   ✅ Created {len(content_blocks)} topic-level ContentBlocks from {len(raw_chunks)} raw chunks")
    return content_blocks, metrics


def match_images_to_chunks(
    chunks: List['ContentBlock'],
    images_by_page: Dict[int, List[dict]],
    image_index: Dict[str, str],
    vision_llm=None
) -> tuple:
    """
    Match extracted images to content chunks based on page numbers.
    Uses descriptions from vision filtering if available.

    Args:
        chunks: List of ContentBlocks with page_number set
        images_by_page: Dict from extract_images_from_pdf() - may have 'description' from vision filter
        image_index: Dict from upload_images_to_r2() mapping key -> URL
        vision_llm: Optional LLM for image descriptions (legacy, prefer vision filtering)

    Returns:
        Tuple of (chunks, failed_descriptions) where failed_descriptions is the
        count of images where describe_image() failed and returned the fallback.
    """
    print("🔗 Matching images to content chunks...")

    images_matched = 0
    failed_descriptions = 0

    for chunk in chunks:
        # Get page range for this chunk
        page_start = getattr(chunk, 'page_start', chunk.page_number)
        page_end = getattr(chunk, 'page_end', chunk.page_number)

        # Initialize figure tracking for this chunk
        chunk.figure_map = {}  # Maps figure_num -> {"url": ..., "description": ...}
        figure_num = 1

        # Collect images from all pages in chunk's range
        for page_num in range(page_start, page_end + 1):
            page_images = images_by_page.get(page_num, [])

            for img in page_images:
                img_idx = img.get("index", 0)
                key = f"page_{page_num}_img_{img_idx}"

                if key in image_index:
                    url = image_index[key]
                    chunk.image_urls.append(url)

                    # Use description from vision filtering if available
                    if img.get("description"):
                        desc = img["description"]
                    elif vision_llm:
                        desc = describe_image(img["image_bytes"], vision_llm)
                        if desc == "Image description unavailable":
                            failed_descriptions += 1
                    else:
                        desc = f"Image from page {page_num}"

                    chunk.image_descriptions.append(desc)

                    # Build figure map for QP generation
                    chunk.figure_map[figure_num] = {
                        "url": url,
                        "description": desc,
                        "page": page_num
                    }
                    figure_num += 1
                    images_matched += 1

    if failed_descriptions:
        print(f"   ⚠️  {failed_descriptions} image descriptions failed (using fallback)")
    print(f"   ✅ Matched {images_matched} images to {len(chunks)} chunks")
    return chunks, failed_descriptions


def build_combined_context_with_figures(block: 'ContentBlock') -> str:
    """
    Build combined_context including text and numbered figure descriptions.
    This context is used for embeddings and QP generation.

    If block.context_prefix is populated (Contextual Retrieval per Anthropic),
    it's prepended so the embedding captures the chunk's situating context.

    Args:
        block: ContentBlock with text_content and figure_map

    Returns:
        Combined context string with optional [CONTEXT] prefix and [FIGURES] section
    """
    parts: List[str] = []

    # Prepend contextual situating prefix (if generated during ingestion).
    # This is what makes the embedding match paraphrased / cross-section queries.
    if getattr(block, 'context_prefix', None):
        parts.append(f"[CONTEXT] {block.context_prefix.strip()}")

    parts.append(block.text_content)

    # Add figure descriptions if any
    if hasattr(block, 'figure_map') and block.figure_map:
        figure_lines = ["\n[FIGURES IN THIS SECTION]"]
        for fig_num, fig_data in sorted(block.figure_map.items()):
            desc = fig_data.get("description", "")
            page = fig_data.get("page", "?")
            figure_lines.append(f"- Figure {fig_num} (p.{page}): {desc}")
        parts.append("\n".join(figure_lines))

    # Add any other captions (from Unstructured, if used)
    if block.image_captions:
        parts.append("\n[IMAGE CAPTIONS]\n" + "\n".join(block.image_captions))

    if block.table_descriptions:
        parts.append("\n[TABLES]\n" + "\n".join(block.table_descriptions))

    return "\n\n".join(parts)
