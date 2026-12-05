import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cv_parser.tools.extract_links import (
    BASE_URL, SECTIONS, extract_site_links, section_links,
)


def dataset(directory):
    return {
        'metadata': {'dir': directory},
        'candidati': [{
            'cod_ente_p': 'CI01', 'cod_ente_p2': 'CI02', 'cod_ente': 'CP011',
            'cod_lista': 123, 'cod_cand': 456,
            'e_file': [{'tp_doc': 'CV', 'f_doc': 'nome cv.pdf'},
                       {'tp_doc': 'CP', 'f_doc': 'casellario.pdf'}],
        }],
    }


class ExtractLinksTests(unittest.TestCase):
    def test_paths_for_all_three_kinds_and_special_uninominal_parent(self):
        directory = 'CAMERA_ITALIA_20220925'
        data = dataset(directory)
        prefix = f'{BASE_URL}/{directory}/candidati/'
        self.assertEqual(section_links(data, directory, 'pluri'),
                         [prefix + 'CI01/CP011/123/456/nome%20cv.pdf'])
        self.assertEqual(section_links(data, directory, 'uni'),
                         [prefix + 'CI02/CP011/456/nome%20cv.pdf'])
        self.assertEqual(section_links(data, directory, 'estero'),
                         [prefix + 'CP011/123/456/nome%20cv.pdf'])
        data['candidati'][0]['cod_ente_p2'] = 'NA1'
        self.assertEqual(section_links(data, directory, 'uni'),
                         [prefix + 'CI01/CP011/456/nome%20cv.pdf'])

    def test_absent_cv_and_invalid_data(self):
        data = dataset('directory')
        data['candidati'][0]['e_file'] = [{'tp_doc': 'CP', 'f_doc': 'cp.pdf'}]
        self.assertEqual(section_links(data, 'directory', 'pluri'), [])
        data['candidati'][0]['e_file'] = None
        self.assertEqual(section_links(data, 'directory', 'pluri'), [])
        with self.assertRaises(ValueError):
            section_links(data, 'wrong-directory', 'pluri')
        data['candidati'] = []
        with self.assertRaises(ValueError):
            section_links(data, 'directory', 'pluri')

    def test_all_six_datasets_and_duplicate_urls(self):
        responses = []
        urls = []
        for section, _, kind in SECTIONS:
            directory = section.rsplit('_', 1)[0] if kind != 'estero' else section
            data = dataset(directory)
            data['candidati'] *= 2
            responses.append(data)
            urls.append(f'{BASE_URL}/{directory}/{section}.json')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'assets' / 'links.txt'
            with patch('cv_parser.tools.extract_links.fetch_json', side_effect=responses) as fetch:
                links = extract_site_links(output)
            self.assertEqual([call.args[0] for call in fetch.call_args_list], urls)
            self.assertEqual(len(links), 6)
            self.assertEqual(output.read_text().splitlines(), links)

    def test_failed_section_does_not_replace_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'links.txt'
            output.write_text('existing\n')
            responses = [dataset('CAMERA_ITALIA_20220925'), OSError('network error')]
            with patch('cv_parser.tools.extract_links.fetch_json', side_effect=responses):
                with self.assertRaisesRegex(ValueError, 'Camera Italia uninominale'):
                    extract_site_links(output)
            self.assertEqual(output.read_text(), 'existing\n')

if __name__ == '__main__':
    unittest.main()
