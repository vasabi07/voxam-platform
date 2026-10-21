"""Mistral OCR 3 POC — A/B comparison vs Gemini vision-first POC.

Uploads a PDF to Mistral, runs OCR, saves per-page markdown + metadata.
Output to scripts/mistral_ocr_out/<pdf_name>/

Usage:
    cd python && uv run python scripts/mistral_ocr_poc.py [pdf_path]
"""
from __future__ import annotations
import os, sys, json, time
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

from mistralai import Mistral


def main():
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "/Users/vasanth/voxam/python/chapter1.pdf"
    pdf_name = Path(pdf_path).stem
    out_dir = Path(__file__).resolve().parent / "mistral_ocr_out" / pdf_name
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"=== Mistral OCR POC ===  pdf={pdf_path}")

    client = Mistral(api_key=os.getenv("MISTRAL_API_KEY"))

    print("Uploading...")
    t_up = time.time()
    with open(pdf_path, "rb") as f:
        uploaded = client.files.upload(
            file={"file_name": Path(pdf_path).name, "content": f.read()},
            purpose="ocr",
        )
    signed = client.files.get_signed_url(file_id=uploaded.id, expiry=1)
    upload_ms = int((time.time() - t_up) * 1000)
    print(f"  upload+signed_url: {upload_ms}ms")

    print("Running OCR...")
    t_ocr = time.time()
    resp = client.ocr.process(
        document={"type": "document_url", "document_url": signed.url},
        model="mistral-ocr-latest",
        include_image_base64=False,
    )
    ocr_ms = int((time.time() - t_ocr) * 1000)
    print(f"  ocr: {ocr_ms}ms ({len(resp.pages)} pages)")

    data = json.loads(resp.model_dump_json())
    pages = data["pages"]

    combined = []
    for p in pages:
        idx = p["index"] + 1  # convert to 1-based
        md = p.get("markdown", "")
        n_imgs = len(p.get("images", []) or [])
        n_tables = len(p.get("tables", []) or [])
        page_path = out_dir / f"page_{idx:02d}.md"
        page_path.write_text(md)
        combined.append(f"<!-- ===== Page {idx} (images={n_imgs} tables={n_tables}) ===== -->")
        combined.append(md)
        combined.append("")
        print(f"  page {idx:2d}: {len(md):5d} chars  images={n_imgs}  tables={n_tables}")

    (out_dir / "combined.md").write_text("\n".join(combined))
    (out_dir / "raw_response.json").write_text(json.dumps(data, indent=2))
    (out_dir / "meta.json").write_text(json.dumps({
        "pdf": pdf_path,
        "pages": len(pages),
        "upload_ms": upload_ms,
        "ocr_ms": ocr_ms,
        "total_ms": upload_ms + ocr_ms,
        "model": data.get("model"),
        "usage_info": data.get("usage_info"),
        "per_page_chars": [len(p.get("markdown", "")) for p in pages],
        "per_page_images": [len(p.get("images", []) or []) for p in pages],
        "per_page_tables": [len(p.get("tables", []) or []) for p in pages],
    }, indent=2))

    total_chars = sum(len(p.get("markdown", "")) for p in pages)
    print(f"\nTotal: {total_chars} chars in {(upload_ms + ocr_ms)/1000:.1f}s")
    print(f"Output: {out_dir}")
    print(f"\nUsage info: {data.get('usage_info')}")


if __name__ == "__main__":
    main()
