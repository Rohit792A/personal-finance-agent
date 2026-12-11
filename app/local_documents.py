"""Local document text and optional OCR, shared by extraction and retrieval."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from pypdf import PdfReader

import config
from exceptions import ExtractionError


def pdf_pages(data):
    reader = PdfReader(BytesIO(data))
    renderer = None
    try:
        for number, page in enumerate(reader.pages, 1):
            text = (page.extract_text(extraction_mode="layout") or "").strip()
            if not text and config.LOCAL_OCR_COMMAND:
                import pypdfium2

                if renderer is None:
                    renderer = pypdfium2.PdfDocument(data)
                with TemporaryDirectory() as directory:
                    image = Path(directory) / "page.png"
                    rendered_page = renderer[number - 1]
                    try:
                        bitmap = rendered_page.render(scale=2)
                        try:
                            bitmap.to_pil().save(image)
                        finally:
                            bitmap.close()
                    finally:
                        rendered_page.close()
                    text = image_text(image)
            if not text:
                raise ExtractionError(f"Page {number} has no readable text. Configure local Tesseract OCR or upload a searchable PDF.")
            yield number, text
    finally:
        if renderer is not None:
            renderer.close()


def image_text(path):
    if not config.LOCAL_OCR_COMMAND:
        raise ExtractionError("Configure LOCAL_OCR_COMMAND with the path to Tesseract to read receipt images.")
    try:
        result = subprocess.run(
            [config.LOCAL_OCR_COMMAND, os.fspath(path), "stdout"],
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ExtractionError("Local OCR failed. Check the Tesseract installation and the image.") from error
    if not result.stdout.strip():
        raise ExtractionError("Local OCR found no readable text.")
    return result.stdout.strip()
