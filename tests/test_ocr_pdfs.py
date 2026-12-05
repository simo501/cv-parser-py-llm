import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cv_parser.tools.ocr_pdfs import process_pdf, sha256, update_failure_links, validate_pdf


class OCRTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'cv.pdf'
        self.source.write_bytes(b'original PDF')
        self.ready, self.forced = self.root / 'ready', self.root / 'forced'
        self.quarantine, self.logs = self.root / 'rejected', self.root / 'logs'
        self.validation = {'text_characters': 100, 'pages': 1, 'pages_without_text': []}

    def process(self, **kwargs):
        return process_pdf(self.source, self.ready, self.forced, self.quarantine,
                           self.logs, set(), 2, 60, **kwargs)

    @patch('cv_parser.tools.ocr_pdfs.ocr_attempt')
    @patch('cv_parser.tools.ocr_pdfs.validate_pdf')
    def test_existing_valid_output_is_kept(self, validate, attempt):
        self.ready.mkdir()
        output = self.ready / self.source.name
        output.write_bytes(b'existing OCR')
        validate.return_value = self.validation
        self.assertEqual(self.process()['status'], 'existing_standard')
        attempt.assert_not_called()
        self.assertEqual(output.read_bytes(), b'existing OCR')
        self.assertEqual(self.source.read_bytes(), b'original PDF')

    @patch('cv_parser.tools.ocr_pdfs.ocr_attempt')
    def test_failed_standard_retries_forced_and_publishes_output(self, attempt):
        def fake(source, output, log, force, jobs, timeout):
            if not force:
                raise ValueError('standard failed')
            output.parent.mkdir()
            output.write_bytes(b'forced OCR')
            return self.validation
        attempt.side_effect = fake
        record = self.process()
        self.assertEqual(record['status'], 'forced_success')
        self.assertEqual([call.args[3] for call in attempt.call_args_list], [False, True])
        self.assertEqual((self.ready / self.source.name).read_bytes(), b'forced OCR')
        self.assertEqual((self.forced / self.source.name).read_bytes(), b'forced OCR')
        self.assertEqual(self.source.read_bytes(), b'original PDF')

    @patch('cv_parser.tools.ocr_pdfs.ocr_attempt', side_effect=ValueError('bad input'))
    @patch('cv_parser.tools.ocr_pdfs.validate_pdf', side_effect=ValueError('blank output'))
    def test_invalid_existing_output_archived_and_both_failures_recorded(self, validate, attempt):
        self.ready.mkdir()
        (self.ready / self.source.name).write_bytes(b'blank PDF')
        record = self.process()
        self.assertEqual(record['status'], 'failed')
        self.assertEqual(attempt.call_count, 2)
        self.assertFalse((self.ready / self.source.name).exists())
        self.assertEqual((self.quarantine / 'invalid_standard' / self.source.name).read_bytes(),
                         b'blank PDF')
        self.assertEqual(self.source.read_bytes(), b'original PDF')

    @patch('cv_parser.tools.ocr_pdfs.ocr_attempt')
    def test_repaired_source_used_and_partial_origin_recorded(self, attempt):
        repairs = self.root / 'repaired'
        repairs.mkdir()
        repaired = repairs / self.source.name
        repaired.write_bytes(b'partial repaired PDF')
        attempt.return_value = self.validation
        record = self.process(repaired_dir=repairs)
        self.assertEqual(attempt.call_args.args[0], repaired)
        self.assertEqual(record['source_kind'], 'repaired_partial')
        self.assertEqual(record['source_sha256'], sha256(self.source))

    @patch('cv_parser.tools.ocr_pdfs.ocr_attempt')
    @patch('cv_parser.tools.ocr_pdfs.validate_pdf')
    def test_changed_source_does_not_reuse_stale_ocr(self, validate, attempt):
        self.ready.mkdir()
        (self.ready / self.source.name).write_bytes(b'stale OCR')
        attempt.return_value = self.validation
        record = self.process(previous={'source_sha256': 'old hash'})
        self.assertEqual(record['status'], 'standard_success')
        attempt.assert_called_once()
        validate.assert_not_called()
        self.assertEqual((self.quarantine / 'changed_source' / 'standard' / self.source.name).read_bytes(),
                         b'stale OCR')

    @patch('cv_parser.tools.ocr_pdfs.subprocess.run')
    def test_watermark_only_pdf_is_not_ready(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, b'Scanned with CamScanner\n\f', b'')
        with self.assertRaisesRegex(ValueError, 'Testo utile insufficiente'):
            validate_pdf(self.source)

    def test_failure_markers_follow_results_without_touching_originals(self):
        failed_dir = self.root / 'failed'
        update_failure_links(self.root, failed_dir, [self.source.name])
        link = failed_dir / self.source.name
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.read_bytes(), self.source.read_bytes())
        update_failure_links(self.root, failed_dir, [])
        self.assertFalse(link.exists())
        self.assertEqual(self.source.read_bytes(), b'original PDF')


if __name__ == '__main__':
    unittest.main()
