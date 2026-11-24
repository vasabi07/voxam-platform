import * as pdfjsLib from "pdfjs-dist";

// Set the worker source for pdf.js. pdf.js 4.x ships the worker as .mjs (the old
// cdnjs ".js" URL returns 404), so use the local copy in public/, like PdfViewer.tsx.
pdfjsLib.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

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
