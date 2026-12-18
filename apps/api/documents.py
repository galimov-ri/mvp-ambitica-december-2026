from io import BytesIO
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from modules.data.catalog import safe_archive

LIMIT = 4_000_000


def extract(name, raw):
    if len(raw) > LIMIT:
        raise ValueError("Максимальный размер файла 4 МБ.")
    ext = Path(name).suffix.lower()
    try:
        if ext in (".docx", ".xlsx"):
            safe_archive(raw)
        if ext == ".txt":
            text = raw.decode("utf-8-sig")
        elif ext == ".docx":
            doc = Document(BytesIO(raw))
            text = "\n".join(
                [p.text for p in doc.paragraphs]
                + [c.text for t in doc.tables for r in t.rows for c in r.cells]
            )
        elif ext == ".xlsx":
            book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
            parts = []
            if len(book.worksheets) > 5:
                raise ValueError()
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                if (sheet.max_row or 0) > 250 or (sheet.max_column or 0) > 30:
                    raise ValueError()
                for row in sheet.iter_rows(max_row=250, max_col=30):
                    parts.extend(
                        str(c.value) for c in row if c.value is not None and c.data_type != "f"
                    )
            text = " ".join(parts)
        elif ext == ".pdf":
            pdf = PdfReader(BytesIO(raw))
            if len(pdf.pages) > 20:
                raise ValueError()
            text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        else:
            raise ValueError()
    except Exception:  # noqa: BLE001 - untrusted file errors may include input or paths
        raise ValueError(
            "Загрузите TXT, DOCX, XLSX или текстовый PDF до 20 страниц, либо вставьте текст."
        ) from None
    if not text.strip() or len(text) > 12000 or "\x00" in text:
        raise ValueError("Вставьте текст брифа длиной до 12 000 символов.")
    return text.strip()
