import * as pdfjsLib from "pdfjs-dist";

// Set the worker source for pdf.js
pdfjsLib.GlobalWorkerOptions.workerSrc = `//cdnjs.cloudflare.com/ajax/libs/pdf.js/${pdfjsLib.version}/pdf.worker.min.js`;

/**
 * Extract page count from a PDF file using pdf.js.
 * Returns 0 for non-PDF files or on error.
 */
export async function getPageCount(file: File): Promise<number> {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
        return 0;
    }

    try {
        const arrayBuffer = await file.arrayBuffer();
        const pdf = await pdfjsLib.getDocument({ data: arrayBuffer }).promise;
        return pdf.numPages;
    } catch (error) {
        console.error("Error counting PDF pages:", error);
        return 0;
    }
}
