# Document Ingestion Pipeline Architecture

A comprehensive analysis of the Voxam document ingestion system, covering document processing for PDF, DOCX, PPTX, Markdown, and images.

---

## 1. High-Level Architecture

```mermaid
flowchart TB
    subgraph Frontend["Frontend (Next.js)"]
        A[IngestionUpload.tsx] --> B[Presigned URL Request]
        B --> C[Direct R2 Upload]
        C --> D[Create DB Record]
        D --> E[Trigger Backend API]
    end

    subgraph Backend["Backend (FastAPI + Celery)"]
        E --> F[Celery Task: ingest_document]
        F --> G[Download from R2]
        G --> H[IngestionPipeline]
    end

    subgraph Pipeline["IngestionPipeline"]
        H --> I{Detect Format}
        I -->|PDF| J[_extract_pdf]
        I -->|DOCX| K[_extract_docx]
        I -->|PPTX| L[_extract_pptx]
        I -->|MD| M[_extract_markdown]
        I -->|Image| N[_extract_image]
        
        J & K & L & M & N --> O[_process_text_to_blocks]
        O --> P[chunk_pages]
        P --> Q[create_hierarchy_with_llm]
        Q --> R[create_topic_content_blocks]
        R --> S[Content Detection & Enrichment]
    end

    subgraph Enrichment["Enrichment Phase"]
        S --> T[Image Extraction & R2 Upload]
        T --> U[Vision LLM Filtering]
        U --> V[Match Images to Chunks]
        V --> W[Generate Embeddings]
        W --> X[Generate Questions]
    end

    subgraph Persistence["Neo4j Persistence"]
        X --> Y[Create Document Node]
        Y --> Z[Create ContentBlock Nodes]
        Z --> AA[Create QuestionSet Nodes]
        AA --> AB[Create Chapter/Section Hierarchy]
    end

    AB --> AC[Update Supabase Status]
    AC --> AD[Deduct Page Credits]
```

---

## 2. Component Breakdown

### 2.1 Frontend: [IngestionUpload.tsx](file:///Users/vasanth/voxam/nextjs/components/copilot/IngestionUpload.tsx)

| Responsibility | Implementation |
|---------------|----------------|
| File Selection | React Dropzone with drag-and-drop |
| PDF Page Count | `pdfjs-dist` for credit estimation |
| Credit Check | Pre-upload validation via API |
| Upload | Presigned URL → Direct R2 upload |
| DB Record | Supabase `Document` table insert |
| Status Updates | Supabase Realtime subscriptions |
| Trigger Ingestion | POST to `/api/documents/ingest` |

**Supported Formats:** PDF, DOCX, DOC, PPTX, PPT, Markdown, PNG, JPG, JPEG, TIFF, BMP, WEBP

### 2.2 Backend Task: [tasks/ingestion.py](file:///Users/vasanth/voxam/python/tasks/ingestion.py)

| Responsibility | Implementation |
|---------------|----------------|
| Task Queue | Celery with Redis broker |
| File Download | boto3 R2 client |
| Pipeline Execution | `IngestionPipeline.ingest_document_fast()` |
| Progress Updates | Redis `set_task_progress()` |
| Credit Deduction | `deduct_pages()` on success |
| Status Updates | Supabase `Document.status` field |
| Cleanup | Temporary file deletion |

### 2.3 Core Pipeline: [ingestion_workflow.py](file:///Users/vasanth/voxam/python/ingestion_workflow.py)

The 3200+ line orchestrator with two pipeline variants:

| Pipeline | Use Case | Speed |
|----------|----------|-------|
| `ingest_document()` | Full extraction with Unstructured | ~5-10 min |
| `ingest_document_fast()` | PyMuPDF-based extraction | ~1-2 min (10x faster) |

---

## 3. Document Type Handling

### 3.1 PDF Extraction

```mermaid
flowchart LR
    A[PDF] --> B{Detect Type}
    B -->|Native Text| C[PyMuPDF get_text]
    B -->|Scanned| D[OCR Pipeline]
    
    C --> E{Encoding Check}
    E -->|Quality OK| F[Use Extracted Text]
    E -->|Quality Issues| G[Per-Page OCR Fallback]
    
    D --> H{Handwriting Detection}
    H -->|Handwritten| I[Gemini OCR]
    H -->|Printed| J[Mistral-Small OCR]
    
    G --> K[Gemini/DeepInfra OCR]
    F & G --> L[Unified Pipeline]
    I & J --> L
```

**Quality Detection** ([encoding_check.py](file:///Users/vasanth/voxam/python/lib/encoding_check.py)):
- Scattered equation detection (isolated variables: `I`, `=`, `t` on separate lines)
- Multi-column artifact detection (repeated text sequences)
- Symbol corruption detection (malformed Unicode, replacement chars)
- Quality score (0-100) triggers OCR if <70

**OCR Providers:**
| Provider | Best For | Model |
|----------|----------|-------|
| Gemini Flash | Handwriting, mixed content | `gemini-2.0-flash` |
| Mistral-Small | Printed, LaTeX/equations | `Mistral-Small-3.1-24B` |
| olmOCR | Scanned documents | `olmOCR-2-7B` |

### 3.2 DOCX Extraction

Uses `python-docx` for lightweight extraction:
```
Word Document → Paragraphs + Tables → ~4000 char segments → Unified Pipeline
```

- Preserves heading styles (`Heading 1`, `Heading 2`)
- Extracts table cell text with pipe separators
- No image extraction (limitation)

### 3.3 PPTX Extraction

Uses `python-pptx`:
```
PowerPoint → Per-Slide Text Frames + Tables → Unified Pipeline
```

- Each slide becomes a logical "page"
- Table text extracted with pipe separators
- No image/shape extraction (limitation)

### 3.4 Markdown Extraction

Direct file read with section splitting:
```
Markdown → Split by ## headers → Unified Pipeline
```

### 3.5 Image Extraction (Standalone)

For uploaded images (PNG, JPEG, TIFF, etc.):
```
Image → detect_handwriting() → Gemini/DeepInfra OCR → Unified Pipeline
```

---

## 4. Unified Pipeline (All Formats Converge Here)

```mermaid
flowchart TD
    A[pages_text: List of str] --> B["chunk_pages()<br/>Smart boundaries, 4000 chars max"]
    B --> C["create_hierarchy_with_llm()<br/>Groq Llama-3.1-8B"]
    C --> D["create_topic_content_blocks()<br/>Section → ContentBlock"]
    D --> E[Content Detection & Enrichment]
    
    E --> E1["detect_content_type()"]
    E --> E2["extract_definitions()"]
    E --> E3["extract_procedure_steps()"]
    E --> E4["extract_equations()"]
    E --> E5["_extract_code_blocks()"]
```

### 4.1 Text Chunking ([text_chunker.py](file:///Users/vasanth/voxam/python/lib/text_chunker.py))

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `max_chars` | 4000 | Maximum chunk size |
| `min_chars` | 500 | Combine tiny paragraphs |
| `overlap` | 200 | Character overlap for context |

**Chunking Strategy:**
1. Split by double newlines (paragraphs)
2. Split large paragraphs by sentences
3. Combine tiny chunks with previous
4. Preserve page markers for tracking

### 4.2 Hierarchy Creation

LLM analyzes chunk previews to create chapter/section structure:

```json
{
  "chapters": [
    {
      "title": "Chapter 1: Introduction",
      "sections": [
        {"title": "1.1 Overview", "chunk_indices": [0, 1, 2]},
        {"title": "1.2 Background", "chunk_indices": [3, 4]}
      ]
    }
  ]
}
```

**Fallback:** Page-based grouping (every 3-5 chunks → section)

### 4.3 Content Detection ([content_detector.py](file:///Users/vasanth/voxam/python/lib/content_detector.py))

Classifies each block into:
- `definition` - Term definitions, glossary
- `example` - Worked examples, problems
- `theorem` - Theorems, lemmas, laws
- `proof` - Mathematical proofs
- `procedure` - Step-by-step instructions
- `code` - Programming code blocks
- `equation` - Standalone equations
- `narrative` - General explanatory text

---

## 5. Image Processing Pipeline (PDFs Only)

```mermaid
flowchart LR
    A[PDF] --> B["extract_images_from_pdf()<br/>PyMuPDF"]
    B --> C[Images by Page Dict]
    C --> D["filter_and_describe_images()<br/>Vision LLM Classification"]
    
    D --> E{Educational?}
    E -->|Yes| F["upload_images_to_r2()"]
    E -->|No| G[Discard]
    
    F --> H["match_images_to_chunks()"]
    H --> I[ContentBlock.figure_map]
```

### 5.1 Image Filtering

Vision LLM (Gemini Flash) classifies each image:
- **Keep:** Diagrams, graphs, flowcharts, anatomy, circuits, equations
- **Discard:** Decorative borders, logos, icons, backgrounds

### 5.2 Image-Chunk Matching

Images matched to ContentBlocks by page range:
```python
block.figure_map = {
    1: {"url": "https://r2.../page_3_img_0.png", "description": "...", "page": 3},
    2: {"url": "https://r2.../page_3_img_1.png", "description": "...", "page": 3}
}
```

---

## 6. Question Generation

### 6.1 Question Distribution

**Per content block:** 12 questions
- 2 per Bloom's level (Remember, Understand, Apply, Analyze, Evaluate, Create)
- 8 MCQ + 4 Long Answer

### 6.2 Question Model

```python
class Question(BaseModel):
    text: str
    bloom_level: BloomLevel  # remember/understand/apply/analyze/evaluate/create
    difficulty: Difficulty    # basic/intermediate/advanced
    question_type: QuestionType  # long_answer/multiple_choice
    expected_time: int        # seconds
    key_points: List[str]     # 2-4 grading points
    options: Optional[List[str]]  # MCQ [A, B, C, D]
    correct_answer: Optional[str] # MCQ letter
    spoken_text: Optional[str]    # TTS-optimized
    spoken_options: Optional[List[str]]  # TTS-optimized MCQ
    figure_ref: Optional[int]     # Links to figure_map
    image_url: Optional[str]
    image_description: Optional[str]
```

### 6.3 LLM Provider

| Provider | Model | Use |
|----------|-------|-----|
| Cerebras | `gpt-oss-120b` | Question generation |
| Groq | `llama-3.1-8b-instant` | Hierarchy creation |

---

## 7. Neo4j Graph Schema

```mermaid
erDiagram
    User ||--o{ Document : UPLOADED
    Document ||--o{ Chapter : HAS_CHAPTER
    Document ||--o{ ContentBlock : HAS_CONTENT_BLOCK
    
    Chapter ||--o{ Section : HAS_SECTION
    Chapter ||--o{ ContentBlock : CONTAINS
    Section ||--o{ ContentBlock : CONTAINS
    
    ContentBlock ||--o| QuestionSet : HAS_QUESTIONS
    
    ContentBlock {
        string block_id PK
        int chunk_index
        string text_content
        string combined_context
        int page_start
        int page_end
        string chapter_title
        string section_title
        float[] embedding
        string[] image_urls
        string[] image_descriptions
        string content_type
        json definitions
        json equations
        json code_blocks
        json tables
    }
    
    QuestionSet {
        string questionset_id PK
        json questions
        int total_count
        json difficulty_distribution
        json bloom_distribution
        string doc_id
    }
```

---

## 8. End-to-End Workflow

### 8.1 Upload Flow (Frontend)

```
1. User selects file(s)
2. PDF page count extracted (pdfjs-dist)
3. Credit check: user.pageCredits >= pageCount
4. Get presigned URL from /api/documents/presigned
5. Direct upload to R2 (bypasses backend)
6. Create Document record in Supabase (status: 'pending')
7. POST /api/documents/ingest with doc_id
8. Subscribe to Supabase Realtime for status updates
```

### 8.2 Ingestion Flow (Backend)

```
1. Celery task receives (doc_id, file_key, user_id)
2. Download file from R2 to /tmp
3. Initialize IngestionPipeline
4. Phase 1: Text Extraction (format-specific)
5. Phase 2: Image Extraction + Vision Filtering (PDFs)
6. Phase 3: Hierarchy Creation (LLM)
7. Phase 4: Image-Chunk Matching
8. Phase 5: Embeddings + Question Generation (parallel)
9. Phase 6: Neo4j Persistence
10. Deduct page credits
11. Update Supabase status → 'ready'
12. Cleanup temp files
```

---

## 9. Identified Flaws & Problems

### 🔴 Critical Flaws

#### Flaw 1: No Retry on Image Description Failure
**Location:** [ingestion_workflow.py:801-848](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L801-L848)

```python
def describe_image(image_bytes: bytes, vision_llm=None) -> str:
    try:
        response = httpx.post(...)
        if response.status_code == 200:
            return result["candidates"][0]["content"]["parts"][0]["text"]
        else:
            print(f"   ⚠️ Gemini error: {response.status_code}")
            return "Image description unavailable"  # 🔴 Silent failure
    except Exception as e:
        return "Image description unavailable"
```

**Impact:** Images with failed descriptions provide zero educational context for question generation, potentially creating poor-quality questions about figures.

**Fix:** Add retry logic with exponential backoff, similar to `_generate_questions()`.

---

#### Flaw 2: Hierarchy Fallback Loses Document Structure
**Location:** [ingestion_workflow.py:987-1015](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L987-L1015)

```python
def _fallback_hierarchy(chunks: List['ContentBlock']) -> dict:
    # Groups every 3-5 chunks into a section with first line as title
    sections = []
    for i in range(0, chunk_count, chunks_per_section):
        first_line = chunks[i].text_content.split('\n')[0][:60]
        sections.append({"title": first_line, "chunk_indices": indices})
    
    return {"chapters": [{"title": "Document Content", "sections": sections}]}
```

**Impact:** When LLM hierarchy fails, all sections end up under a single "Document Content" chapter with arbitrary titles. This degrades:
- Navigation experience
- RAG retrieval (no chapter/section context)
- Question relevance (no topic grouping)

**Fix:** Implement secondary hierarchy detection using regex patterns for common headings (Chapter, Section, Unit, Part, etc.).

---

#### Flaw 3: Chunk Indices Can Be Out of Bounds (LLM Hallucination)
**Location:** [ingestion_workflow.py:1074-1076](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L1074-L1076)

```python
# Validate indices
valid_indices = [i for i in chunk_indices if 0 <= i < len(raw_chunks)]
if not valid_indices:
    continue  # 🔴 Entire section is silently skipped
```

**Impact:** If LLM hallucinates chunk indices, sections with no valid indices are silently dropped. Content could be missing from the final graph with no indication to the user.

**Fix:** Log missing sections, count orphan chunks (chunks not assigned to any section), and include in summary.

---

#### Flaw 4: Empty Text Blocks Can Reach Neo4j
**Location:** [ingestion_workflow.py:2756-2761](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L2756-L2761)

```python
# Validation: Skip blocks with empty text_content
if not block.text_content or not block.text_content.strip():
    print(f"⚠️  Skipping block {i} - empty text_content")
    skipped_blocks += 1
    continue
```

**Impact:** This validation happens at persist time, but empty blocks have already been processed (embeddings, questions attempted). Wasted compute and potential ghost QuestionSets.

**Fix:** Validate blocks immediately after extraction, before enrichment phase.

---

### 🟡 Moderate Flaws

#### Flaw 5: No Image Extraction for DOCX/PPTX
**Location:** [ingestion_workflow.py:1717-1773](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L1717-L1773) (DOCX), [1775-1819](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L1775-L1819) (PPTX)

**Impact:** Educational diagrams in Word/PowerPoint documents are completely ignored. Students uploading lecture slides or course materials lose critical visual content.

**Severity:** Moderate - many educational materials are PowerPoint-based.

**Fix:** Use `python-docx` for embedded images, `python-pptx` for slide images, with same R2 upload + vision filtering pipeline.

---

#### Flaw 6: Question Generation Rate Limiting Not Adaptive
**Location:** [ingestion_workflow.py:2376-2382](file:///Users/vasanth/voxam/python/ingestion_workflow.py#L2376-L2382)

```python
if response.status_code == 429:
    if attempt < max_retries:
        time.sleep(2 ** attempt)  # Fixed exponential backoff
        continue
    return []  # 🟡 Returns empty after max retries
```

**Impact:** Fixed retry delays don't account for Cerebras rate limit windows. High-volume documents may hit persistent rate limits, resulting in content blocks with zero questions.

**Fix:** Parse `Retry-After` header if present, implement jitter, consider request queuing.

---

#### Flaw 7: Page Credits Deducted on Partial Success
**Location:** [tasks/ingestion.py](file:///Users/vasanth/voxam/python/tasks/ingestion.py)

```python
# Credits deducted after pipeline.ingest_document() returns
# But what if only 50% of blocks were enriched successfully?
deduct_pages(user_id, page_count)
```

**Impact:** User pays full credits even if question generation failed for many blocks, or images weren't processed.

**Fix:** Calculate "effective pages" based on successful enrichment ratio.

---

#### Flaw 8: Concurrent R2 Uploads Can Overwhelm Connection
**Location:** [ingestion_workflow.py](file:///Users/vasanth/voxam/python/ingestion_workflow.py) - `upload_images_to_r2()`

**Impact:** For documents with many images (e.g., 100+ image textbook), concurrent uploads may hit connection limits or timeouts.

**Fix:** Add connection pooling, chunked upload batching.

---

### 🟢 Minor Flaws

#### Flaw 9: Hardcoded LLM Models
**Location:** Multiple places in `ingestion_workflow.py`

```python
model = "llama-3.1-8b-instant" if GROQ_API_KEY else ...
model = "gpt-oss-120b"
```

**Impact:** Cannot easily switch models without code changes.

**Fix:** Move to configuration file or environment variables.

---

#### Flaw 10: No Progress Granularity Within Phases
**Location:** [tasks/ingestion.py](file:///Users/vasanth/voxam/python/tasks/ingestion.py)

**Impact:** Frontend shows phase transitions but not progress within phases (e.g., "Generating questions for block 3/10").

**Fix:** Add sub-phase progress updates.

---

## 10. Robustness Analysis for Document Types

| Document Type | Text Extraction | Image Extraction | Hierarchy | Questions | Overall |
|--------------|-----------------|------------------|-----------|-----------|---------|
| Native PDF (text-rich) | ✅ Excellent | ✅ Full pipeline | ✅ LLM | ✅ Full | ⭐⭐⭐⭐⭐ |
| Scanned PDF (printed) | ✅ OCR fallback | ✅ Full pipeline | ✅ LLM | ✅ Full | ⭐⭐⭐⭐ |
| Scanned PDF (handwritten) | ⚠️ Gemini OCR | ✅ Full pipeline | ⚠️ May struggle | ⚠️ Variable | ⭐⭐⭐ |
| DOCX (text-rich) | ✅ Good | ❌ Not implemented | ✅ LLM | ✅ Full | ⭐⭐⭐⭐ |
| DOCX (image-heavy) | ✅ Good | ❌ Missing | ⚠️ Missing context | ⚠️ Incomplete | ⭐⭐ |
| PPTX (text-rich) | ✅ Slide-by-slide | ❌ Not implemented | ✅ LLM | ✅ Full | ⭐⭐⭐⭐ |
| PPTX (visual-heavy) | ⚠️ Limited | ❌ Missing | ⚠️ Missing context | ⚠️ Incomplete | ⭐⭐ |
| Markdown | ✅ Direct read | N/A | ✅ LLM | ✅ Full | ⭐⭐⭐⭐⭐ |
| Single Image | ✅ OCR | N/A | ⚠️ Limited | ⚠️ Limited | ⭐⭐⭐ |

---

## 11. Recommendations

### High Priority

1. **Implement DOCX/PPTX Image Extraction**
   - Use `python-docx` for embedded images
   - Use `python-pptx` for slide images
   - Apply same vision filtering pipeline

2. **Add Retry Logic to Image Description**
   - 3 retries with exponential backoff
   - Track and report failure rate in summary

3. **Validate Blocks Before Enrichment**
   - Filter empty blocks immediately after extraction
   - Log content quality metrics

4. **Track Orphan Chunks in Hierarchy**
   - Count chunks not assigned to any section
   - Include in summary for debugging

### Medium Priority

5. **Implement Secondary Hierarchy Detection**
   - Regex patterns for Chapter/Section/Unit markers
   - Use as fallback when LLM hierarchy fails

6. **Proportional Credit Deduction**
   - Track successful enrichment ratio
   - Deduct credits based on actual success

7. **Add Request Queuing for Rate Limits**
   - Implement a token bucket for LLM calls
   - Better distribute requests over time

### Low Priority

8. **Externalize Model Configuration**
   - Move model names to config file
   - Allow per-document model selection

9. **Granular Progress Updates**
   - Report block-level progress within phases
   - Estimated time remaining

10. **Connection Pooling for R2**
    - Batch uploads in groups of 10
    - Add retry with exponential backoff

---

## 12. Summary

The ingestion pipeline is **well-architected** with:
- ✅ Robust format detection and extraction
- ✅ Intelligent OCR fallback for quality issues
- ✅ LLM-powered hierarchy and question generation
- ✅ Vision LLM filtering for educational images
- ✅ Neo4j graph persistence with rich metadata

**Key Gaps:**
- ❌ No image extraction for DOCX/PPTX
- ❌ Silent failures in image description
- ❌ Hierarchy fallback loses structure
- ❌ Full credits charged on partial success

**For "all types of docs" suitability:**
- PDF (native/scanned): **Excellent**
- DOCX/PPTX (text-rich): **Good**
- DOCX/PPTX (image-heavy): **Needs work**
- Handwritten scans: **Variable quality**
