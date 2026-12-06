import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cv_parser.models import EducationResult, Qualification
from cv_parser.openai import extract_education


def record(**changes):
    values = dict(university='Istituzione restituita da Luna', institution_raw='Nome diverso',
                  institution_resolution='explicit', institution_evidence='Citazione ricostruita',
                  degree_type='LICEO', field_of_study='Classico', graduation_year=1976,
                  graduation_grade='53/60', grade_evidence='Voto 53/60', status='COMPLETED',
                  evidence='Citazione assente dal testo')
    values.update(changes)
    return Qualification(**values)


def extract(records):
    response = SimpleNamespace(status='completed', output_parsed=EducationResult(education=records))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=response)))
    return extract_education(client, 'Testo originale con layout diverso', 'test-model')


class EducationEvidenceTests(unittest.TestCase):
    def test_explicit_model_output_is_preserved_including_school_grade(self):
        qualification = record()
        self.assertEqual(extract([qualification]).education[0], qualification)

    def test_empty_or_missing_quotes_do_not_reject_qualifications(self):
        qualifications = [record(evidence='', institution_evidence=None, grade_evidence=None), record()]
        self.assertEqual(len(extract(qualifications).education), 2)

    def test_national_lookup_associates_indirect_institutions(self):
        for city, expected in [('Parma', 'Università degli studi di Parma'), ('Roma', None)]:
            with self.subTest(city=city):
                qualification = record(university=None, institution_raw='Facoltà di '+city,
                    study_city=city, institution_resolution='ambiguous', degree_type='LAUREA_INDEFINITO',
                    field_of_study='Fisica', graduation_year=2022)
                result = extract([qualification]).education[0]
                self.assertEqual(result.university, expected)
                self.assertEqual(result.institution_resolution, 'resolved' if expected else 'ambiguous')

    def test_catalogue_failure_never_rejects_model_output(self):
        qualification = record(university=None, institution_resolution='ambiguous')
        with patch('cv_parser.institutions.resolve_institution', side_effect=OSError):
            result = extract([qualification]).education[0]
        self.assertEqual(result.evidence, qualification.evidence)
        self.assertEqual(result.institution_resolution, 'ambiguous')

    def test_schema_still_rejects_invalid_categories(self):
        with self.assertRaises(ValueError):
            record(degree_type='not-a-category')
