"""PDF image extraction, significance filtering, captioning and R2 upload."""
from typing import List, Optional, Dict, Any
import time
from ingest.clients import R2_PUBLIC_URL, _get_gemini_model, upload_to_r2


# ============================================================
# PyMuPDF Image Extraction
# ============================================================

def extract_images_from_pdf(
    file_path: str,
    min_width: int = 120,
    min_height: int = 120,
    min_bytes: int = 5000,
    max_aspect_ratio: float = 5.0,
    skip_header_footer_pct: float = 0.05
) -> Dict[int, List[dict]]:
    """
    Extract images from PDF using PyMuPDF with light filtering.
    Let vision LLM do the heavy lifting for educational vs decorative classification.

    Args:
        file_path: Path to PDF file
        min_width: Minimum image width in pixels (120 - only filter tiny icons)
        min_height: Minimum image height in pixels (120 - only filter tiny icons)
        min_bytes: Minimum file size in bytes (5KB - filter only very tiny images)
        max_aspect_ratio: Max width/height ratio (5:1 - filter extreme banners)
        skip_header_footer_pct: Skip images in top/bottom X% of page (0.05 = 5%)

    Returns:
        Dict mapping page_number (1-indexed) -> list of image dicts
    """
    import fitz
    from PIL import Image
    from io import BytesIO

    print("🖼️  Extracting images from PDF with PyMuPDF...")

    doc = fitz.open(file_path)
    images_by_page: Dict[int, List[dict]] = {}
    total_images = 0
    filtered_count = 0
    filter_reasons = {"size": 0, "dimensions": 0, "aspect": 0, "position": 0}

    for page_num, page in enumerate(doc):
        page_images = []
        image_list = page.get_images(full=True)
        page_height = page.rect.height

        for img_idx, img in enumerate(image_list):
            try:
                xref = img[0]
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                image_ext = base_image["ext"]

                # Filter 1: Minimum file size (skip tiny images)
                if len(image_bytes) < min_bytes:
                    filtered_count += 1
                    filter_reasons["size"] += 1
                    continue

                # Filter 2: Check actual dimensions
                width, height = None, None
                try:
                    pil_img = Image.open(BytesIO(image_bytes))
                    width, height = pil_img.size

                    # Skip small images (icons, bullets, small logos)
                    if width < min_width or height < min_height:
                        filtered_count += 1
                        filter_reasons["dimensions"] += 1
                        continue

                    # Skip very wide/narrow images (headers, banners, dividers)
                    aspect_ratio = max(width / height, height / width)
                    if aspect_ratio > max_aspect_ratio:
                        filtered_count += 1
                        filter_reasons["aspect"] += 1
                        continue

                except Exception:
                    # If we can't read dimensions, apply stricter size filter
                    if len(image_bytes) < 30000:
                        filtered_count += 1
                        filter_reasons["size"] += 1
                        continue

                # Get image position on page
                img_rects = page.get_image_rects(xref)
                bbox = img_rects[0] if img_rects else None
                y_pos = bbox.y0 if bbox else 0

                # Filter 3: Skip images in header/footer regions
                if bbox and page_height > 0:
                    y_center = (bbox.y0 + bbox.y1) / 2
                    relative_pos = y_center / page_height
                    # Skip if in top X% or bottom X% of page
                    if relative_pos < skip_header_footer_pct or relative_pos > (1 - skip_header_footer_pct):
                        filtered_count += 1
                        filter_reasons["position"] += 1
                        continue

                page_images.append({
                    "image_bytes": image_bytes,
                    "ext": image_ext,
                    "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1] if bbox else None,
                    "y_pos": y_pos,
                    "page": page_num + 1,
                    "width": width,
                    "height": height
                })
                total_images += 1

            except Exception as e:
                print(f"   ⚠️ Error extracting image {img_idx} from page {page_num + 1}: {e}")
                continue

        # Sort by y-position (reading order)
        if page_images:
            page_images.sort(key=lambda x: x["y_pos"])
            for idx, img in enumerate(page_images):
                img["index"] = idx
            images_by_page[page_num + 1] = page_images

    doc.close()
    print(f"   ✅ Extracted {total_images} images, filtered {filtered_count} (size:{filter_reasons['size']}, dim:{filter_reasons['dimensions']}, aspect:{filter_reasons['aspect']}, pos:{filter_reasons['position']})")
    return images_by_page


def classify_and_describe_image(
    image_bytes: bytes,
    page_num: int,
    vision_model: str = "gemini"  # Using Gemini Flash for higher rate limits
) -> Optional[Dict[str, Any]]:
    """
    Use vision LLM to classify image as educational or decorative, and describe if educational.
    Single API call does both filtering and description.

    Args:
        image_bytes: Raw image bytes
        page_num: Page number for context
        vision_model: Vision model to use (default: gemini)

    Returns:
        Dict with {"is_educational": bool, "description": str} or None on error
    """
    import json
    from PIL import Image
    from io import BytesIO

    prompt = f"""Analyze this image from an educational document (page {page_num}).

TASK: Determine if this is an EDUCATIONAL image or DECORATIVE/JUNK.

EDUCATIONAL images include:
- Diagrams explaining concepts or processes
- Charts, graphs showing data
- Figures illustrating scientific/technical concepts
- Flowcharts, mind maps
- Labeled illustrations (anatomy, circuits, etc.)
- Maps, timelines
- Mathematical figures, geometric shapes with labels

DECORATIVE/JUNK images include:
- Logos, brand marks, watermarks
- Page headers, footers, borders
- Decorative icons, bullet points
- Background patterns, textures
- Stock photos used for decoration
- Clipart without educational value
- Author photos, publisher logos

Respond in JSON format ONLY:
{{
    "is_educational": true or false,
    "description": "Factual description of the image content (2-3 sentences). What does it show? What concepts does it illustrate?" OR null if decorative
}}"""

    try:
        model = _get_gemini_model()
        pil_img = Image.open(BytesIO(image_bytes))
        resp = model.generate_content([prompt, pil_img])
        content = (resp.text or "").strip()

        # Strip markdown code fences if present
        if "```json" in content:
            content = content.split("```json", 1)[1].split("```", 1)[0]
        elif "```" in content:
            content = content.split("```", 1)[1].split("```", 1)[0]

        return json.loads(content.strip())
    except Exception as e:
        # Return None so filter_and_describe_images() takes its
        # fallback_on_failure path and keeps the image with a placeholder
        # caption (instead of silently dropping it as decorative).
        print(f"   ⚠️ Vision classification failed (page {page_num}): {type(e).__name__}: {str(e)[:160]}")
        return None


def filter_and_describe_images(
    images_by_page: Dict[int, List[dict]],
    vision_model: str = "gemini",
    max_concurrent: int = 5,  # Gemini has higher rate limits
    max_retries: int = 2,
    fallback_on_failure: bool = True
) -> Dict[int, List[dict]]:
    """
    Apply vision LLM filtering to extracted images.
    Removes decorative images and adds descriptions to educational ones.

    Args:
        images_by_page: Output from extract_images_from_pdf()
        vision_model: Vision model for classification
        max_concurrent: Max parallel API calls
        max_retries: Retry count for failed API calls
        fallback_on_failure: If True, keep images that fail classification (assume educational)

    Returns:
        Filtered images_by_page with 'description' field added to educational images
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    total_images = sum(len(imgs) for imgs in images_by_page.values())
    if total_images == 0:
        return images_by_page

    print(f"🔍 Classifying {total_images} images with vision LLM...")

    # Flatten for parallel processing
    all_images = []
    for page_num, images in images_by_page.items():
        for img in images:
            all_images.append((page_num, img))

    educational_count = 0
    decorative_count = 0
    failed_count = 0

    def process_image_with_retry(page_num: int, img: dict) -> tuple:
        """Process image with retry logic."""
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                result = classify_and_describe_image(
                    img["image_bytes"],
                    page_num,
                    vision_model
                )
                if result is not None:
                    return page_num, img, result, None
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    time.sleep(1 * (attempt + 1))  # Exponential backoff
        return page_num, img, None, last_error

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = [
            executor.submit(process_image_with_retry, page_num, img)
            for page_num, img in all_images
        ]

        for future in as_completed(futures):
            try:
                page_num, img, result, error = future.result()

                if error:
                    failed_count += 1
                    if fallback_on_failure:
                        # Assume educational if we can't classify - better to keep than lose
                        img["description"] = f"Image from page {page_num} (classification unavailable)"
                        img["is_educational"] = True
                        img["classification_failed"] = True
                        educational_count += 1
                    else:
                        img["is_educational"] = False
                elif result and result.get("is_educational"):
                    img["description"] = result.get("description", "Educational image")
                    img["is_educational"] = True
                    educational_count += 1
                else:
                    img["is_educational"] = False
                    decorative_count += 1
            except Exception as e:
                # Future itself failed
                failed_count += 1
                print(f"   ⚠️ Unexpected error processing image: {e}")

    # Filter out decorative images
    filtered_by_page = {}
    for page_num, images in images_by_page.items():
        educational = [img for img in images if img.get("is_educational", False)]
        if educational:
            # Re-index after filtering
            for idx, img in enumerate(educational):
                img["index"] = idx
            filtered_by_page[page_num] = educational

    status_parts = [f"{educational_count} educational", f"{decorative_count} decorative removed"]
    if failed_count > 0:
        status_parts.append(f"{failed_count} failed (kept as fallback)" if fallback_on_failure else f"{failed_count} failed")
    print(f"   ✅ Vision filter: {', '.join(status_parts)}")

    return filtered_by_page


def upload_images_to_r2(
    images_by_page: Dict[int, List[dict]],
    doc_id: str,
    max_concurrent: int = 10
) -> Dict[str, str]:
    """
    Upload all extracted images to R2 in parallel.

    Args:
        images_by_page: Dict mapping page_num -> list of image dicts
        doc_id: Document ID for R2 path
        max_concurrent: Max parallel uploads (default 10)

    Returns:
        Dict mapping "page_N_img_M" -> image_url
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    print("📤 Uploading images to R2...")

    # Collect all upload tasks
    upload_tasks = []
    for page_num in sorted(images_by_page.keys()):
        for img in images_by_page[page_num]:
            img_idx = img["index"]
            ext = img.get("ext", "png")
            file_key = f"documents/{doc_id}/images/p{page_num}_img{img_idx}.{ext}"
            content_type = f"image/{ext}" if ext != "jpg" else "image/jpeg"
            upload_tasks.append((page_num, img_idx, img["image_bytes"], file_key, content_type))

    if not upload_tasks:
        return {}

    # Upload in parallel
    def do_upload(task):
        page_num, img_idx, image_bytes, file_key, content_type = task
        url = upload_to_r2(image_bytes, file_key, content_type)
        if url:
            print(f"   📤 Uploaded to R2: {file_key}")
            return f"page_{page_num}_img_{img_idx}", url
        return None, None

    image_index: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = [executor.submit(do_upload, task) for task in upload_tasks]
        for future in as_completed(futures):
            key, url = future.result()
            if key and url:
                image_index[key] = url

    print(f"   ✅ Uploaded {len(image_index)} images to R2")
    return image_index


def _r2_key_from_url(url: Optional[str]) -> Optional[str]:
    """Strip the R2 public-URL prefix to recover the durable file_key.

    The image_url stored on ContentBlocks is `f"{R2_PUBLIC_URL}/{file_key}"`.
    Question nodes only need the `file_key` so we can sign per-session URLs at
    /start-exam-session time instead of leaking the public dev domain.
    """
    if not url:
        return None
    prefix = R2_PUBLIC_URL.rstrip("/") + "/"
    if url.startswith(prefix):
        return url[len(prefix):]
    return None


def describe_image(image_bytes: bytes, vision_llm=None, max_retries: int = 2) -> str:
    """
    Generate a factual description of an image using Gemini Flash.
    Focuses on WHAT is shown, not interpretation.

    Note: vision_llm parameter is kept for backward compatibility but ignored.
    We use Gemini directly via the SDK for proper auth.
    """
    from PIL import Image
    from io import BytesIO

    prompt = """Describe what this image shows factually. Include:
- Type of visual (diagram, graph, flowchart, table, photo, illustration)
- All visible labels, text, and numbers
- Spatial relationships (what connects to what)
- Data values if present

Be specific and factual. Do NOT explain concepts or summarize - just describe what is visible.

Example: "Diagram of a neuron showing: cell body labeled 'soma' in center, dendrites branching left, single axon extending right with myelin sheath segments (labeled), terminal buttons at end. Arrow indicates signal direction from dendrites to axon terminal."
"""

    try:
        model = _get_gemini_model()
    except Exception as e:
        print(f"   ⚠️ Gemini SDK setup failed: {type(e).__name__}: {e}")
        return "Image description unavailable"

    try:
        pil_img = Image.open(BytesIO(image_bytes))
    except Exception as e:
        print(f"   ⚠️ Could not open image bytes: {type(e).__name__}: {e}")
        return "Image description unavailable"

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            resp = model.generate_content([prompt, pil_img])
            text = (resp.text or "").strip()
            if text:
                return text
            last_error = "Empty response"
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
        if attempt < max_retries:
            time.sleep(2 ** attempt)
            continue
    print(f"   ⚠️ Image description failed after {max_retries + 1} attempts: {last_error}")
    return "Image description unavailable"

    # Should not reach here, but just in case
    print(f"   ⚠️ Image description failed: {last_error}")
    return "Image description unavailable"
