"""Extract text from the formats supported by the existing project."""
import importlib.util
import subprocess
import tempfile
from pathlib import Path

# Reuse the existing pdftotext conversion rather than duplicating its invocation.
_spec = importlib.util.spec_from_file_location('pdf_converter', Path(__file__).with_name('translate-pdf-2-text.py'))
_converter = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_converter)


def extract_text(path, use_ocr=True):
    if path.suffix.lower() == '.txt':
        # Older Xpdf conversions may use Latin-1 instead of UTF-8.
        data = path.read_bytes()
        try:
            return data.decode('utf-8-sig')
        except UnicodeDecodeError:
            return data.decode('latin-1')
    if path.suffix.lower() != '.pdf':
        raise ValueError('Unsupported file format')
    with tempfile.TemporaryDirectory(prefix='cv-education-') as directory:
        temporary = Path(directory)
        pdf = path
        if use_ocr:
            pdf = temporary / 'ocr.pdf'
            # Match the existing OCR script: Italian, skip text, rotate and deskew.
            subprocess.run(
                ['ocrmypdf', '-l', 'ita', '--skip-text', '--rotate-pages', '--deskew', str(path), str(pdf)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
        error = _converter.convert_pdf(pdf, temporary)
        if error:
            raise ValueError('PDF text extraction failed')
        return (temporary / (pdf.stem + '.txt')).read_text(encoding='utf-8')
