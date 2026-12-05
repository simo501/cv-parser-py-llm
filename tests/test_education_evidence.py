import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cv_parser.batch import run_batch, write_csv
from cv_parser.models import EducationResult, Qualification
from cv_parser.openai import InvalidEvidenceError, InvalidGradeError, InvalidInstitutionError, extract_education
from cv_parser.pdf_text import convert_pdf


def qualification(**changes):
    values = dict(university='Università di Pisa', institution_raw='Università di Pisa',
                  institution_resolution='explicit', institution_evidence='Università di Pisa',
                  degree_type='LAUREA_INDEFINITO', field_of_study='Fisica',
                  graduation_year=1998, graduation_grade='110/110',
                  grade_evidence='Voto della laurea: 110/110', status='COMPLETED',
                  evidence='1998 Laurea in Fisica')
    values.update(changes)
    return Qualification(**values)


def extract(text, records):
    response = SimpleNamespace(status='completed', output_parsed=EducationResult(education=records))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=response)))
    return extract_education(client, text, 'test-model')


def indirect_qualification(city, subject, **changes):
    designation = f'Facoltà di {city}'
    values = dict(university=None, institution_raw=designation, study_city=city,
                  institution_resolution='ambiguous', institution_evidence=designation,
                  field_of_study=subject, evidence=f'Laurea in {subject}',
                  graduation_grade=None, grade_evidence=None, graduation_year=None, status='UNKNOWN')
    values.update(changes)
    return qualification(**values)


class EducationEvidenceTests(unittest.TestCase):
    def test_shared_heading_and_grade_separate_from_title(self):
        text = 'Università di Pisa\n1998 Laurea in Fisica\n2002 Dottorato in Fisica\nVoto della laurea: 110/110'
        doctorate = qualification(evidence='2002 Dottorato in Fisica', graduation_year=2002,
                                  degree_type='DOTTORATO', graduation_grade=None, grade_evidence=None)
        result = extract(text, [qualification(), doctorate])
        self.assertEqual(len(result.education), 2)
        self.assertEqual(result.education[0].graduation_grade, '110/110')
        self.assertIsNone(result.education[1].graduation_grade)

    def test_every_quote_must_be_verbatim(self):
        text = 'Università di Pisa\n1998 Laurea in Fisica\nVoto della laurea: 110/110'
        for field in ('evidence', 'institution_evidence', 'grade_evidence'):
            with self.subTest(field=field), self.assertRaises(InvalidEvidenceError):
                extract(text, [qualification(**{field: 'invented quotation'})])

    def test_grade_and_honors_must_be_in_grade_quote(self):
        text = 'Università di Pisa\n1998 Laurea in Fisica\nVoto della laurea: 110/110'
        with self.assertRaises(InvalidGradeError):
            extract(text, [qualification(graduation_grade='110/110 e lode')])

    def test_unique_city_and_course_resolve_using_the_national_catalogue(self):
        examples = [('Firenze', 'Medicina', 'Università degli studi di Firenze'),
                    ('Parma', 'Fisica', 'Università degli studi di Parma')]
        for city, subject, expected in examples:
            with self.subTest(city=city, subject=subject):
                record = indirect_qualification(city, subject)
                result, = extract(f'{record.institution_raw}\n{record.evidence}', [record]).education
                self.assertEqual(result.university, expected)
                self.assertEqual(result.institution_resolution, 'resolved')
                self.assertEqual(result.institution_raw, f'Facoltà di {city}')
                self.assertEqual(result.institution_evidence, f'Facoltà di {city}')

    def test_calendar_year_checks_both_overlapping_academic_years(self):
        # A second university appears in Palermo's medicine data in 2023/24.
        examples = [(2022, 'Università degli studi di Palermo'), (2023, None),
                    (2024, None), (None, None), (1995, None)]
        for year, expected in examples:
            with self.subTest(year=year):
                status = 'COMPLETED' if year else 'UNKNOWN'
                record = indirect_qualification('Palermo', 'Medicina e Chirurgia', graduation_year=year,
                                                status=status)
                text = f'{record.institution_raw}\n{record.evidence}'
                if year:
                    text += f'\nTitolo conseguito nel {year}'
                result, = extract(text, [record]).education
                self.assertEqual(result.university, expected)
                self.assertEqual(result.institution_resolution, 'resolved' if expected else 'ambiguous')
                self.assertEqual(result.graduation_year, year)
                self.assertEqual(result.status, status)
                self.assertEqual(result.evidence, 'Laurea in Medicina e Chirurgia')

    def test_multiple_candidates_unavailable_course_or_two_study_sites_stay_ambiguous(self):
        examples = [('Roma', 'Medicina', 'Sapienza'),
                    ('Firenze', 'Studi su una disciplina non censita', None),
                    ('Parma e Roma', 'Fisica', None)]
        for city, subject, guess in examples:
            with self.subTest(city=city, subject=subject):
                record = indirect_qualification(city, subject, university=guess,
                    institution_resolution='resolved' if guess else 'ambiguous')
                result, = extract(f'{record.institution_raw}\n{record.evidence}', [record]).education
                self.assertIsNone(result.university)
                self.assertEqual(result.institution_resolution, 'ambiguous')

    def test_catalogue_requires_a_quoted_subject_and_cannot_use_an_unrelated_birthplace(self):
        record = indirect_qualification('Parma', 'Fisica', evidence='Laurea triennale')
        result, = extract('Facoltà di Parma\nLaurea triennale', [record]).education
        self.assertIsNone(result.university)
        self.assertEqual(result.institution_resolution, 'ambiguous')

        record = indirect_qualification('Parma', 'Fisica', institution_raw='Facoltà di Scienze',
                                        institution_evidence='Facoltà di Scienze')
        with self.assertRaises(InvalidInstitutionError):
            extract('Nato a Parma\nFacoltà di Scienze\nLaurea in Fisica', [record])

    def test_city_in_the_title_quote_can_support_the_lookup(self):
        record = indirect_qualification('Parma', 'Fisica', institution_raw='Facoltà di Scienze',
                                        institution_evidence='Facoltà di Scienze',
                                        evidence='Laurea in Fisica, sede di Parma')
        result, = extract('Facoltà di Scienze\nLaurea in Fisica, sede di Parma', [record]).education
        self.assertEqual(result.university, 'Università degli studi di Parma')
        self.assertEqual(result.institution_resolution, 'resolved')

    def test_selecting_one_of_two_cited_campuses_cannot_disambiguate_the_university(self):
        joint = 'Facoltà di Scienze, sedi di Parma e Roma'
        record = indirect_qualification('Parma', 'Fisica', institution_raw=joint, institution_evidence=joint)
        result, = extract(joint + '\nLaurea in Fisica', [record]).education
        self.assertIsNone(result.university)
        self.assertEqual(result.institution_resolution, 'ambiguous')

    def test_degree_catalogue_does_not_resolve_school_doctorate_or_university_master(self):
        for degree_type, title in [('LICEO', 'Liceo con indirizzo Fisica'),
                                   ('DOTTORATO', 'Dottorato in Fisica'),
                                   ('MASTER_I_LIVELLO', 'Master di primo livello in Fisica')]:
            with self.subTest(degree_type=degree_type):
                record = indirect_qualification('Parma', 'Fisica', degree_type=degree_type, evidence=title)
                result, = extract(f'{record.institution_raw}\n{title}', [record]).education
                self.assertIsNone(result.university)
                self.assertEqual(result.institution_resolution, 'ambiguous')

    def test_unapproved_name_expansion_is_rejected(self):
        with self.assertRaises(InvalidInstitutionError):
            extract('Università di Pisa\n1998 Laurea in Fisica\nVoto della laurea: 110/110',
                    [qualification(university='Università inventata', institution_resolution='resolved')])

    def test_explicit_rome_heading_can_support_a_separate_degree(self):
        heading = 'Università La Sapienza di Roma'
        title = 'Laurea in Medicina'
        record = qualification(university=heading, institution_raw=heading,
            institution_evidence=heading, institution_resolution='explicit',
            field_of_study='Medicina', evidence=title, graduation_grade=None, grade_evidence=None)
        result = extract(heading + '\nFacoltà di Medicina\n' + title, [record])
        self.assertEqual(result.education[0].university, heading)
        self.assertEqual(result.education[0].institution_resolution, 'explicit')

    def test_export_retains_provenance_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'education.csv'
            saved = EducationResult(education=[qualification(study_city='Pisa')])
            write_csv(path, {'cv.txt': {'result': saved.model_dump(mode='json')}})
            with path.open(newline='') as source:
                row = next(csv.DictReader(source))
            self.assertEqual(row['institution_raw'], 'Università di Pisa')
            self.assertEqual(row['study_city'], 'Pisa')
            self.assertEqual(row['institution_resolution'], 'explicit')
            self.assertEqual(row['grade_evidence'], 'Voto della laurea: 110/110')

    @patch('cv_parser.pdf_text.subprocess.run')
    def test_conversion_requests_layout(self, run):
        run.return_value.returncode = 0
        convert_pdf(Path('cv.pdf'), Path('/tmp'))
        self.assertEqual(run.call_args.args[0][:4], ['pdftotext', '-layout', '-enc', 'UTF-8'])

    def test_prompt_change_invalidates_cached_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / 'inputs'
            inputs.mkdir()
            (inputs / 'cv.txt').write_text('Laurea in Fisica')
            output = root / 'education.csv'
            with patch('cv_parser.batch.extract_education', return_value=EducationResult(education=[])) as api:
                run_batch(inputs, output, 'test', object())
                run_batch(inputs, output, 'test', object())
                self.assertEqual(api.call_count, 1)
                with patch('cv_parser.batch.PROMPT', 'changed prompt'):
                    run_batch(inputs, output, 'test', object())
                self.assertEqual(api.call_count, 2)


if __name__ == '__main__':
    unittest.main()
