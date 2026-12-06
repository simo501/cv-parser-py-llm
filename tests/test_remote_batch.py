import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cv_parser.remote_batch import run_remote


class RemoteBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        inputs = self.root / 'input'
        inputs.mkdir()
        for name in ('a', 'b', 'c'):
            (inputs / (name + '.txt')).write_text('Laurea in Fisica')
        self.args = Namespace(input_dir=inputs, output=self.root / 'education.csv',
                              model='gpt-6-luna', no_ocr=True, limit=2,
                              prepare_only=True, retry_failed=False, wait=False)
        self.client = Mock()
        self.client.files.create.return_value = SimpleNamespace(id='file-input')
        self.client.batches.create.return_value = SimpleNamespace(id='batch-1', status='validating')

    def state(self):
        return json.loads((self.root / 'education.csv.batch/state.json').read_text())

    def finish(self, rows, status='completed'):
        self.client.batches.retrieve.return_value = SimpleNamespace(
            id='batch-1', status=status, output_file_id='file-output', error_file_id=None)
        self.client.files.content.return_value = SimpleNamespace(text='\n'.join(map(json.dumps, rows)))

    def row(self, key, payload=None):
        return {'custom_id': key, 'response': {'status_code': 200, 'body': {
            'status': 'completed', 'usage': {'input_tokens': 100, 'output_tokens': 10},
            'output': [{'type': 'message', 'content': [{'type': 'output_text',
                        'text': json.dumps(payload or {'education': []})}]}]}}}

    def test_prepare_is_local_strict_and_limits_selected_documents(self):
        run_remote(self.args, self.client)
        self.client.assert_not_called()
        self.client.files.create.assert_not_called()
        state = self.state()
        self.assertEqual(len(state['documents']), 2)
        job = state['jobs'][0]
        path = self.root / 'education.csv.batch' / (job['local_id'] + '.input.jsonl')
        requests = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(len(requests), 2)
        body = requests[0]['body']
        self.assertEqual(body['model'], 'gpt-6-luna')
        self.assertFalse(body['store'])
        self.assertTrue(body['text']['format']['strict'])
        self.assertEqual(body['input'][1]['content'], 'Laurea in Fisica')

    def test_unordered_partial_expired_results_and_retry_only_failures(self):
        run_remote(self.args, self.client)
        self.args.prepare_only = False
        self.finish([self.row('cv-000001')], status='expired')
        self.assertEqual(run_remote(self.args, self.client), 1)
        self.assertEqual(set(self.state()['results']), {'cv-000001'})
        self.assertEqual(set(self.state()['failures']), {'cv-000000'})
        run_remote(self.args, self.client)
        self.assertEqual(self.client.batches.create.call_count, 1)
        self.args.retry_failed = True
        self.finish([self.row('cv-000000')])
        self.assertEqual(run_remote(self.args, self.client), 0)
        self.assertEqual(self.state()['jobs'][1]['keys'], ['cv-000000'])
        self.assertEqual(len(self.state()['results']), 2)
        self.assertEqual(self.client.batches.create.call_count, 2)

    def test_nonverbatim_evidence_preserved_after_schema_parsing(self):
        run_remote(self.args, self.client)
        self.args.prepare_only = False
        qualification = dict(university=None, degree_type='LAUREA_INDEFINITO',
                             field_of_study='Fisica', graduation_year=None,
                             status='UNKNOWN', evidence='Invented text')
        self.finish([self.row('cv-000000', {'education': [qualification]}), self.row('cv-000001')])
        self.assertEqual(run_remote(self.args, self.client), 0)
        self.assertEqual(self.state()['results']['cv-000000']['result']['education'][0]['evidence'], 'Invented text')

    def test_disconnect_recovers_submitted_job_without_second_create(self):
        run_remote(self.args, self.client)
        self.args.prepare_only = False
        self.client.batches.create.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            run_remote(self.args, self.client)
        job = self.state()['jobs'][0]
        recovered = SimpleNamespace(id='batch-1', status='completed', metadata={'cv_job': job['local_id']})
        self.client.batches.list.return_value = [recovered]
        self.finish([self.row('cv-000001'), self.row('cv-000000')])
        self.assertEqual(run_remote(self.args, self.client), 0)
        self.assertEqual(self.client.batches.create.call_count, 1)

    def test_changed_input_uses_original_frozen_text_and_changed_config_is_rejected(self):
        run_remote(self.args, self.client)
        (self.args.input_dir / 'a.txt').write_text('Changed after preparation')
        self.args.prepare_only = False
        self.finish([self.row('cv-000000'), self.row('cv-000001')])
        self.assertEqual(run_remote(self.args, self.client), 0)
        with patch('cv_parser.remote_batch.configuration_hash', return_value='changed'):
            with self.assertRaises(ValueError):
                run_remote(self.args, self.client)

    def test_large_jobs_are_split_and_unknown_identifiers_rejected(self):
        with patch('cv_parser.remote_batch.MAX_REQUESTS', 1):
            run_remote(self.args, self.client)
        self.assertEqual(len(self.state()['jobs']), 2)
        self.args.prepare_only = False
        self.finish([self.row('unexpected-id')])
        with self.assertRaises(ValueError):
            run_remote(self.args, self.client)

    def test_modified_snapshot_is_rejected_before_upload(self):
        run_remote(self.args, self.client)
        (self.root / 'education.csv.batch/cv-000000.txt').write_text('Changed snapshot')
        self.args.prepare_only = False
        self.finish([self.row('cv-000000'), self.row('cv-000001')])
        with self.assertRaises(ValueError):
            run_remote(self.args, self.client)
        self.client.files.create.assert_not_called()


if __name__ == '__main__':
    unittest.main()
