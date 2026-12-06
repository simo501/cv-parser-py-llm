"""Persist and resume OpenAI Batch jobs for the education extraction pipeline."""

import json
import fcntl
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from .batch import atomic_write, configuration_hash, file_hash, write_csv
from .documents import extract_text
from .models import EducationResult
from .openai import PROMPT
from .institutions import enrich_institution
from .tools.count_pdf_tokens import response_format

TERMINAL = {'completed', 'failed', 'expired', 'cancelled'}
MAX_BYTES = 190_000_000
MAX_REQUESTS = 50_000


def save(path, value):
    atomic_write(path, lambda stream: json.dump(value, stream, ensure_ascii=False, indent=2))


def prepare(input_dir, output, model, use_ocr, limit):
    root = output.with_name(output.name + '.batch')
    if root.exists():
        raise ValueError('Batch directory already exists')
    paths = sorted(p for p in input_dir.iterdir() if p.is_file() and not p.is_symlink()
                   and p.suffix.lower() in {'.pdf', '.txt'})
    if limit is not None:
        paths = paths[:limit]
    if not paths:
        raise ValueError('No documents selected')
    final_root = root
    root = Path(tempfile.mkdtemp(prefix=output.name + '.preparing-', dir=output.parent))
    state = {'version': 1, 'input_dir': str(input_dir.resolve()), 'model': model,
             'ocr': use_ocr, 'limit': limit, 'configuration': configuration_hash(),
             'documents': {}, 'jobs': [], 'results': {}, 'failures': {}}
    # Freeze the actual sent text, so later validation uses exactly that text.
    for index, path in enumerate(paths):
        key = f'cv-{index:06d}'
        document = {'filename': path.name, 'sha256': file_hash(path)}
        state['documents'][key] = document
        try:
            text = extract_text(path, use_ocr=use_ocr)
            if not text.strip() or file_hash(path) != document['sha256']:
                raise ValueError('Empty or changed source')
            snapshot = root / (key + '.txt')
            snapshot.write_text(text, encoding='utf-8')
            document['text_sha256'] = file_hash(snapshot)
        except Exception as exc:
            state['failures'][key] = type(exc).__name__
    save(root / 'state.json', state)
    root.rename(final_root)
    return final_root, state


def make_jobs(root, state, keys):
    lines, size = [], 0

    def finish():
        job_id = uuid.uuid4().hex
        path = root / (job_id + '.input.jsonl')
        atomic_write(path, lambda stream: stream.writelines(lines))
        state['jobs'].append({'local_id': job_id, 'keys': [json.loads(line)['custom_id'] for line in lines],
                              'input_sha256': file_hash(path), 'status': 'prepared'})

    for key in keys:
        document = state['documents'][key]
        if 'text_sha256' not in document:
            continue
        text_path = root / (key + '.txt')
        if file_hash(text_path) != document['text_sha256']:
            raise ValueError('Saved CV text changed')
        body = {'model': state['model'], 'store': False,
                'input': [{'role': 'system', 'content': PROMPT},
                          {'role': 'user', 'content': text_path.read_text(encoding='utf-8')}],
                'text': response_format()}
        line = json.dumps({'custom_id': key, 'method': 'POST', 'url': '/v1/responses',
                           'body': body}, ensure_ascii=False) + '\n'
        length = len(line.encode('utf-8'))
        if length > MAX_BYTES:
            state['failures'][key] = 'RequestTooLarge'
            continue
        if lines and (size + length > MAX_BYTES or len(lines) >= MAX_REQUESTS):
            finish()
            lines, size = [], 0
        lines.append(line)
        size += length
    if lines:
        finish()
    save(root / 'state.json', state)


def submit(client, root, state, job):
    state_path = root / 'state.json'
    if job.get('batch_id'):
        return
    if job['status'] == 'submitting':
        # Recover an accepted request after a disconnect before persisting its ID.
        matches = [batch for batch in client.batches.list(limit=100)
                   if (batch.metadata or {}).get('cv_job') == job['local_id']]
        if len(matches) != 1:
            raise ValueError('Uncertain submission: check OpenAI batches before creating another job')
        batch = matches[0]
    else:
        path = root / (job['local_id'] + '.input.jsonl')
        if file_hash(path) != job['input_sha256']:
            raise ValueError('Batch input changed')
        for key in job['keys']:
            if file_hash(root / (key + '.txt')) != state['documents'][key]['text_sha256']:
                raise ValueError('Saved CV text changed')
        if not job.get('file_id'):
            with path.open('rb') as stream:
                job['file_id'] = client.files.create(file=stream, purpose='batch').id
            save(state_path, state)
        job['status'] = 'submitting'
        save(state_path, state)
        batch = client.batches.create(input_file_id=job['file_id'], endpoint='/v1/responses',
                                      completion_window='24h', metadata={'cv_job': job['local_id']})
    job['batch_id'] = batch.id
    job['status'] = batch.status
    save(state_path, state)


def collect(client, root, state, job, batch):
    rows = {}
    for kind in ('output', 'error'):
        file_id = getattr(batch, kind + '_file_id', None)
        if not file_id:
            continue
        path = root / (job['local_id'] + '.' + kind + '.jsonl')
        if not path.exists():
            content = client.files.content(file_id).text
            atomic_write(path, lambda stream: stream.write(content))
        for line in path.read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            key = row.get('custom_id')
            if key not in job['keys'] or key in rows:
                raise ValueError('Unknown or duplicate result identifier')
            rows[key] = row
    for key in job['keys']:
        try:
            row = rows.get(key, {})
            response = row.get('response') or {}
            if row.get('error') or response.get('status_code') != 200:
                raise ValueError('Missing or unsuccessful response')
            body = response['body']
            if body.get('status') != 'completed':
                raise ValueError('Incomplete response')
            parts = [part for item in body.get('output', []) if item.get('type') == 'message'
                     for part in item.get('content', [])]
            if any(part.get('type') == 'refusal' for part in parts):
                raise ValueError('Refused response')
            payload = ''.join(part['text'] for part in parts if part.get('type') == 'output_text')
            result = EducationResult.model_validate_json(payload)
            document = state['documents'][key]
            for qualification in result.education:
                enrich_institution(qualification)
            state['results'][key] = {'result': result.model_dump(mode='json'), 'usage': body.get('usage')}
            state['failures'].pop(key, None)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            state['results'].pop(key, None)
            state['failures'][key] = type(exc).__name__
    job['collected'] = True
    save(root / 'state.json', state)


def export(output, state):
    records = {state['documents'][key]['filename']: value for key, value in state['results'].items()}
    failures = [state['documents'][key]['filename'] for key in state['failures']]
    write_csv(output, records, failures)
    print(f"Validated {len(records)}/{len(state['documents'])} CVs; {len(failures)} failed")


def reimport_saved(output):
    """Rebuild the CSV from downloaded responses using current schema and lookup."""
    root = output.with_name(output.name + '.batch')
    with output.with_name(output.name + '.batch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads((root / 'state.json').read_text(encoding='utf-8'))
        for job in state['jobs']:
            if not job.get('collected'):
                raise ValueError('Collect all jobs before local reimport')
        # Back up before replacing previous validation results.
        save(root / 'state.before_reimport.json', state)
        for job in state['jobs']:
            batch = SimpleNamespace(**{
                kind + '_file_id': 'local' if (root / (job['local_id'] + '.' + kind + '.jsonl')).exists() else None
                for kind in ('output', 'error')
            })
            collect(None, root, state, job, batch)
        state['configuration'] = configuration_hash()
        state['validation'] = 'schema-only'
        save(root / 'state.json', state)
        export(output, state)
        return int(bool(state['failures']))


def run_remote(args, client=None):
    args.output.parent.mkdir(parents=True, exist_ok=True)
    lock_path = args.output.with_name(args.output.name + '.batch.lock')
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another process is using this Batch output')
        return _run_remote(args, client)


def _run_remote(args, client):
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    root = output.with_name(output.name + '.batch')
    state_path = root / 'state.json'
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding='utf-8'))
        if (state['version'] != 1 or state['configuration'] != configuration_hash()
                or state['input_dir'] != str(args.input_dir.resolve()) or state['model'] != args.model
                or state['ocr'] != (not args.no_ocr) or state['limit'] != args.limit):
            raise ValueError('Batch configuration changed; choose another output')
    else:
        if output.exists() or output.with_name(output.name + '.state.json').exists():
            raise ValueError('Output already belongs to another extraction')
        root, state = prepare(args.input_dir, output, args.model, not args.no_ocr, args.limit)
    if not state['jobs']:
        make_jobs(root, state, sorted(set(state['documents']) - set(state['failures'])))
    if args.retry_failed:
        if any(not job.get('collected') for job in state['jobs']):
            raise ValueError('Collect all existing jobs before retrying failed CVs')
        make_jobs(root, state, sorted(state['failures']))
    if args.prepare_only:
        print(f"Prepared {len(state['documents'])} CVs in {root}")
        return 0
    if client is None:
        from openai import OpenAI
        client = OpenAI()
    for job in state['jobs']:
        if not job.get('collected'):
            submit(client, root, state, job)
    while True:
        pending = False
        for job in state['jobs']:
            if job.get('collected'):
                continue
            batch = client.batches.retrieve(job['batch_id'])
            job['status'] = batch.status
            counts = getattr(batch, 'request_counts', None)
            if counts is not None:
                job['request_counts'] = counts.model_dump(mode='json')
            errors = getattr(batch, 'errors', None)
            if errors is not None:
                details = errors.model_dump(mode='json') if hasattr(errors, 'model_dump') else errors
                job['errors'] = details
                print('Batch validation errors: ' + json.dumps(details, ensure_ascii=False))
            save(state_path, state)
            print(f"{batch.id}: {batch.status}")
            if counts is not None:
                print(f"Remote requests: {counts.completed}/{counts.total} completed; {counts.failed} failed")
            if batch.status in TERMINAL:
                collect(client, root, state, job, batch)
            else:
                pending = True
        export(output, state)
        if not pending or not args.wait:
            return 0 if pending else int(bool(state['failures']))
        time.sleep(60)
