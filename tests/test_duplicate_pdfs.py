import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, ByteStringObject, DecodedStreamObject, NameObject,
)

from cv_parser.tools.remove_duplicate_pdfs import pdf_sha256, remove_duplicates


def create_pdf(path, label, content=b'', encrypted=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    writer.add_metadata({'/Author': label, '/CreationDate': label})
    metadata = DecodedStreamObject()
    metadata.set_data(f'<metadata>{label}</metadata>'.encode())
    metadata[NameObject('/Type')] = NameObject('/Metadata')
    metadata[NameObject('/Subtype')] = NameObject('/XML')
    reference = writer._add_object(metadata)
    writer.root_object[NameObject('/Metadata')] = reference
    page[NameObject('/Metadata')] = reference
    stream = DecodedStreamObject()
    stream.set_data(content)
    page[NameObject('/Contents')] = writer._add_object(stream)
    writer._ID = ArrayObject([ByteStringObject(label.encode())] * 2)
    if encrypted:
        writer.encrypt('password')
    writer.write(path)


class DuplicatePDFTests(unittest.TestCase):
    def test_metadata_ignored_but_page_content_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, copy, different = [root / name for name in ('a.pdf', 'b.pdf', 'c.pdf')]
            create_pdf(first, 'first')
            create_pdf(copy, 'second')
            create_pdf(different, 'third', b'0 0 20 20 re f')
            self.assertNotEqual(first.read_bytes(), copy.read_bytes())
            self.assertEqual(pdf_sha256(first), pdf_sha256(copy))
            self.assertNotEqual(pdf_sha256(first), pdf_sha256(different))

    def test_preview_deletion_and_invalid_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, copy = root / 'a.pdf', root / 'b.PDF'
            create_pdf(first, 'first')
            create_pdf(copy, 'second')
            original = first.read_bytes()
            self.assertFalse(remove_duplicates(root))
            self.assertTrue(copy.exists())
            invalid, encrypted = root / 'bad.pdf', root / 'encrypted.pdf'
            invalid.write_bytes(b'not a PDF')
            create_pdf(encrypted, 'secret', encrypted=True)
            other = root / 'keep.txt'
            other.write_bytes(original)
            link = root / '0.pdf'
            link.symlink_to(first)
            self.assertTrue(remove_duplicates(root, delete=True))
            self.assertFalse(copy.exists())
            self.assertEqual(first.read_bytes(), original)
            for path in (invalid, encrypted, other, link):
                self.assertTrue(path.exists())


if __name__ == '__main__':
    unittest.main()
