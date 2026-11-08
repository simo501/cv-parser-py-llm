import importlib.util
import tempfile
import unittest
import json
import sys
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = load('generator', 'database-generator.py')
parser = load('parser', 'ollama-data-parser.py')


class PipelineTests(unittest.TestCase):
    def test_context_matches_full_and_truncated_university(self):
        found = generator.word_with_context('Laurea presso Università di Roma e universit', ['universit'])
        self.assertEqual(len(found), 2)
        self.assertIn('Università', found[0].testo)

    def test_folder_without_trailing_slash_and_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'Tito_Rossi.txt').write_text('Diploma liceo', encoding='utf-8')
            (folder / 'ignored.pdf').write_text('università', encoding='utf-8')
            output = folder / 'result.json'
            generator.dump_by_keywords(folder, ['diploma'], output)
            from models_database import BodyUtenti
            result = BodyUtenti.model_validate_json(output.read_text(encoding='utf-8'))
            self.assertEqual([user.nome for user in result.utenti], ['Tito Rossi'])
            self.assertEqual(len(result.utenti[0].occorrenze), 1)

    def test_response_labels_and_colons(self):
        response = 'Corso di Laurea: Data: Science\nUniversità: Roma\nVoto di Laurea: 110'
        self.assertEqual(parser.ollama_response_parser(response), ('Roma', 'Data: Science', '110'))
        self.assertEqual(parser.ollama_response_parser('invalid'), ('', '', ''))

    def test_context_preserves_grade_punctuation(self):
        result = generator.word_with_context('Università di Roma, voto 110/110 e lode.', ['universit'])
        self.assertIn('110/110', result[0].testo)

    def test_education_section_stops_at_next_heading(self):
        text = 'Profilo\nAltro\nISTRUZIONE E FORMAZIONE\nLaurea in fisica\nRoma\nCOMPETENZE\nPython'
        result = generator.select_education_text(text)
        self.assertEqual(result[0].parola, 'sezione')
        self.assertIn('Laurea in fisica', result[0].testo)
        self.assertNotIn('Python', result[0].testo)

    def test_overlapping_keyword_windows_are_merged(self):
        text = 'Laurea in fisica presso Università di Roma, voto 110/110.'
        result = generator.select_education_text(text)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].parola, 'contesto')
        self.assertIn('110/110', result[0].testo)

    def test_fallback_and_empty_text(self):
        text = 'Nessun titolo riconoscibile in questo testo.'
        result = generator.select_education_text(text)
        self.assertEqual((result[0].parola, result[0].testo), ('testo_completo', text))
        self.assertEqual(generator.select_education_text('   '), [])

    def test_parser_sends_fallback_context(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'input.json'
            output = Path(directory) / 'output.json'
            source.write_text(json.dumps({'utenti': [{'nome': 'A', 'occorrenze': [
                {'parola': 'testo_completo', 'testo': 'CV integrale'}]}]}))
            from unittest.mock import Mock
            chat = Mock(return_value=SimpleNamespace(message=SimpleNamespace(content='Università: Roma\nCorso: Fisica')))
            with patch.dict(sys.modules, {'ollama': SimpleNamespace(chat=chat)}):
                parser.build_json(source, output)
            self.assertEqual(chat.call_args.kwargs['messages'][0]['content'], 'CV integrale')

    def test_response_handles_formatting_and_missing_values(self):
        response = '- **Università:** Roma\n- **Corso:** Informatica\n- **Voto:** non specificato'
        self.assertEqual(parser.ollama_response_parser(response), ('Roma', 'Informatica', ''))

    def test_resume_after_ollama_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source, output = folder / 'input.json', folder / 'output.json'
            source.write_text(json.dumps({'utenti': [
                {'nome': 'A', 'occorrenze': [{'parola': 'universit', 'testo': 'A'}]},
                {'nome': 'B', 'occorrenze': [{'parola': 'universit', 'testo': 'B'}]},
            ]}), encoding='utf-8')
            good = SimpleNamespace(message=SimpleNamespace(content='Università: Roma\nCorso: Informatica'))
            from unittest.mock import Mock
            chat = Mock(side_effect=[good, RuntimeError('offline')])
            with patch.dict(sys.modules, {'ollama': SimpleNamespace(chat=chat)}):
                with self.assertRaises(RuntimeError):
                    parser.build_json(source, output)
                self.assertFalse(output.exists())
                chat.side_effect = [good]
                parser.build_json(source, output)
                self.assertEqual(chat.call_count, 3)
            self.assertEqual(len(json.loads(output.read_text())['utenti']), 2)
            self.assertFalse((folder / 'output.json.checkpoint').exists())


if __name__ == '__main__':
    unittest.main()
