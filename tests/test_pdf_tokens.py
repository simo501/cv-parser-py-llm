import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from cv_parser.tools.count_pdf_tokens import count_directory, pdf_request, response_format


class PDFTokenTests(unittest.TestCase):
    def test_request_contains_pdf_prompt_and_strict_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'personal-name.pdf'
            path.write_bytes(b'%PDF-example')
            request = pdf_request(path, 'gpt-6.1-sol', 'high')
            item = request['input'][1]['content'][0]
            self.assertEqual(item['filename'], 'document.pdf')
            self.assertEqual(base64.b64decode(item['file_data'].split(',', 1)[1]), path.read_bytes())
            self.assertEqual(item['detail'], 'high')
            self.assertTrue(request['text']['format']['strict'])
            schema = response_format()['format']['schema']
            qualification = schema['$defs']['Qualification']
            self.assertIn('graduation_grade', qualification['required'])
            self.assertNotIn('default', qualification['properties']['graduation_grade'])
            for name in ('institution_raw', 'institution_resolution', 'institution_evidence', 'study_city',
                         'grade_evidence'):
                self.assertIn(name, qualification['required'])
                self.assertNotIn('default', qualification['properties'][name])

    def test_counts_resume_failures_and_changed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.pdf').write_bytes(b'%PDF-A')
            (root / 'b.pdf').write_bytes(b'%PDF-B')
            output = root / 'tokens.json'
            count = Mock(side_effect=[SimpleNamespace(input_tokens=123), RuntimeError('private text')])
            client = SimpleNamespace(responses=SimpleNamespace(input_tokens=SimpleNamespace(count=count)))
            self.assertEqual(count_directory(client, root, output), 1)
            report = json.loads(output.read_text())
            self.assertEqual(report['total_input_tokens'], 123)
            self.assertEqual(report['failed'], 1)
            self.assertNotIn('private text', output.read_text())
            count.side_effect = [SimpleNamespace(input_tokens=456)]
            self.assertEqual(count_directory(client, root, output), 0)
            self.assertEqual(count.call_count, 3)
            self.assertEqual(json.loads(output.read_text())['total_input_tokens'], 579)
            (root / 'a.pdf').write_bytes(b'%PDF-changed')
            count.side_effect = [SimpleNamespace(input_tokens=200)]
            count_directory(client, root, output)
            self.assertEqual(json.loads(output.read_text())['total_input_tokens'], 656)
            with self.assertRaises(ValueError):
                count_directory(client, root, output, detail='low')


if __name__ == '__main__':
    unittest.main()
