"""Content-based upload validation.

The extension check that already existed (".xlsx"/".pdf") only looks at the
filename, which the client fully controls -- renaming a script or malformed
archive to "report.xlsx" sails right through it. These helpers add a cheap
magic-byte check so what actually reaches openpyxl/pdfplumber at least has
the file signature it claims to have, before any parsing is attempted.

This is a defense-in-depth check, not a full content sandbox: it stops the
"wrong file type wearing a costume" class of problem, not a maliciously
crafted-but-genuine PDF/XLSX exploiting a parser bug. Keep the extraction
libraries (pdfplumber, openpyxl, pypdfium2, Tesseract) up to date for that.
"""
from fastapi import HTTPException

# .xlsx/.xlsm are zip containers -- the zip local-file-header magic number.
_ZIP_MAGIC = b"PK\x03\x04"
_PDF_MAGIC = b"%PDF-"


def assert_looks_like_xlsx(data: bytes, filename: str) -> None:
    if not data.startswith(_ZIP_MAGIC):
        raise HTTPException(
            422, f"{filename} doesn't look like a valid .xlsx file "
                 f"(unexpected file signature)")


def assert_looks_like_pdf(data: bytes, filename: str) -> None:
    if not data.startswith(_PDF_MAGIC):
        raise HTTPException(
            422, f"{filename} doesn't look like a valid .pdf file "
                 f"(unexpected file signature)")
