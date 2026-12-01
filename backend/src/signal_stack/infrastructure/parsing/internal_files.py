from __future__ import annotations

import csv
import io
from pathlib import Path

import openpyxl
from pypdf import PdfReader


def parse_internal_file(filename: str, content: bytes) -> str:
    """Extract readable UTF-8 text from uploaded CSV, Excel, PDF, or text files."""
    ext = Path(filename).suffix.lower()

    if ext in (".txt", ".md", ".log"):
        return content.decode("utf-8", errors="replace").strip()

    if ext == ".csv":
        decoded = content.decode("utf-8", errors="replace")
        reader = csv.reader(io.StringIO(decoded))
        lines = [" | ".join(cell.strip() for cell in row if cell.strip()) for row in reader]
        return "\n".join(line for line in lines if line).strip()

    if ext in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            sections: list[str] = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows_text: list[str] = []
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        rows_text.append(" | ".join(vals))
                if rows_text:
                    sections.append(f"[Sheet: {sheet_name}]\n" + "\n".join(rows_text))
            return "\n\n".join(sections).strip()
        finally:
            wb.close()

    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        return "\n\n".join(p for p in pages if p).strip()

    raise ValueError(
        f"Unsupported file type '{ext}'. Supported types: .csv, .xlsx, .pdf, .txt, .md"
    )
