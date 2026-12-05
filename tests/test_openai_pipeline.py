import csv
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cv_parser.models import DegreeType, EducationResult, Qualification, Status
from cv_parser.documents import extract_text
from cv_parser.batch import run_batch, write_csv
from cv_parser.openai import extract_education, InvalidEvidenceError


def qualification(**changes):
    values = dict(university='Università di Roma', degree_type=DegreeType.LAUREA_MAGISTRALE,
                  institution_raw='Università di Roma', institution_resolution='explicit',
                  institution_evidence='Università di Roma',
                  field_of_study='Fisica, teorica', graduation_year=None,
                  status=Status.UNKNOWN, evidence='Laurea in Fisica')
    values.update(changes)
    return Qualification(**values)


class OpenAIPipelineTests(unittest.TestCase):
    def test_text_encodings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'cv.txt'
            for encoding in ('utf-8', 'latin-1'):
                path.write_bytes('Università di Roma'.encode(encoding))
                self.assertEqual(extract_text(path), 'Università di Roma')

    def test_degree_types_and_validation(self):
        self.assertNotEqual(DegreeType.LAUREA_MAGISTRALE, DegreeType.MASTER_I_LIVELLO)
        self.assertNotEqual(DegreeType.MASTER_I_LIVELLO, DegreeType.MASTER_II_LIVELLO)
        self.assertEqual(qualification(degree_type='MASTER_II_LIVELLO').degree_type, DegreeType.MASTER_II_LIVELLO)
        self.assertEqual(qualification(degree_type='LAUREA_INDEFINITO').degree_type, DegreeType.LAUREA_INDEFINITO)
        self.assertEqual(qualification(degree_type='MASTER').degree_type, DegreeType.MASTER)
        with self.assertRaises(ValueError):
            qualification(degree_type='unrecognized')

    def test_secondary_school_and_university_in_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out.csv'
            school = qualification(university='Liceo Galilei', degree_type='LICEO',
                                   field_of_study='Scientifico', evidence='Liceo Galilei')
            result = EducationResult(education=[school, qualification()])
            write_csv(output, {'cv.txt': {'result': result.model_dump(mode='json')}})
            with output.open(encoding='utf-8', newline='') as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]['university'], 'Liceo Galilei')
            self.assertEqual(rows[0]['degree_type'], 'LICEO')
            self.assertEqual(rows[1]['degree_type'], 'LAUREA_MAGISTRALE')

    def test_structured_request_and_nonempty_evidence(self):
        result = EducationResult(education=[qualification()])
        client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(status='completed', output_parsed=result))))
        self.assertEqual(extract_education(client, 'Università di Roma\nLaurea in Fisica', 'model'), result)
        self.assertFalse(client.responses.parse.call_args.kwargs['store'])
        with self.assertRaises(InvalidEvidenceError):
            extract_education(client, 'different text', 'model')
        client.responses.parse.return_value = SimpleNamespace(
            status='completed', output_parsed=EducationResult(education=[qualification(evidence='  ')])
        )
        with self.assertRaises(ValueError):
            extract_education(client, 'Laurea in Fisica', 'model')
        client.responses.parse.return_value = SimpleNamespace(status='incomplete', output_parsed=None)
        with self.assertRaises(ValueError):
            extract_education(client, 'Laurea in Fisica', 'model')

    def test_csv_multiple_and_empty_with_unicode(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out.csv'
            records = {
                'uno.pdf': {'result': EducationResult(education=[qualification(), qualification(degree_type=DegreeType.DOTTORATO)]).model_dump(mode='json')},
                'vuoto.txt': {'result': {'education': []}},
            }
            write_csv(output, records)
            with output.open(encoding='utf-8', newline='') as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]['field_of_study'], 'Fisica, teorica')
            self.assertEqual(rows[0]['graduation_year'], '')
            self.assertEqual(rows[-1]['filename'], 'vuoto.txt')
            self.assertEqual(rows[-1]['status'], '')

    def test_graduation_grades_preserved_per_qualification(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'grades.csv'
            qualifications = [
                qualification(graduation_grade='110/110, con lode'),
                qualification(graduation_grade='105/110'),
            ]
            # Old state files did not have a graduation_grade field.
            old_result = qualification().model_dump(mode='json')
            old_result.pop('graduation_grade')
            records = {
                'a.txt': {'result': EducationResult(education=qualifications).model_dump(mode='json')},
                'b.txt': {'result': {'education': [old_result]}},
            }
            write_csv(output, records)
            with output.open(encoding='utf-8', newline='') as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([row['graduation_grade'] for row in rows],
                             ['110/110, con lode', '105/110', ''])

    def test_failure_retry_resume_and_changed_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / 'cv'
            inputs.mkdir()
            (inputs / 'a.txt').write_text('A')
            (inputs / 'b.txt').write_text('B')
            output = root / 'out.csv'
            empty = EducationResult(education=[])
            messages = io.StringIO()
            with contextlib.redirect_stdout(messages), patch('cv_parser.batch.extract_education', side_effect=[empty, RuntimeError('secret')]) as api:
                self.assertEqual(run_batch(inputs, output, 'test', object()), 1)
                self.assertEqual(api.call_count, 2)
            self.assertIn('Failed: b.txt', messages.getvalue())
            self.assertNotIn('secret', messages.getvalue())
            with output.open(encoding='utf-8', newline='') as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([(row['filename'], row['status']) for row in rows],
                             [('a.txt', ''), ('b.txt', 'FAILED')])
            with patch('cv_parser.batch.extract_education', return_value=empty) as api:
                self.assertEqual(run_batch(inputs, output, 'test', object()), 0)
                self.assertEqual(api.call_count, 1)
            with output.open(encoding='utf-8', newline='') as file:
                self.assertEqual([row['status'] for row in csv.DictReader(file)], ['', ''])
            (inputs / 'a.txt').write_text('changed')
            with patch('cv_parser.batch.extract_education', side_effect=RuntimeError('fail')):
                self.assertEqual(run_batch(inputs, output, 'test', object()), 1)
            with output.open(encoding='utf-8', newline='') as file:
                self.assertEqual([(row['filename'], row['status']) for row in csv.DictReader(file)],
                                 [('a.txt', 'FAILED'), ('b.txt', '')])

    def test_first_file_failure_can_be_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.txt').write_text('A')
            output = root / 'result.csv'
            with patch('cv_parser.batch.extract_education', side_effect=RuntimeError('offline')):
                self.assertEqual(run_batch(root, output, 'test', object()), 1)
            with patch('cv_parser.batch.extract_education', return_value=EducationResult(education=[])):
                self.assertEqual(run_batch(root, output, 'test', object()), 0)


if __name__ == '__main__':
    unittest.main()
