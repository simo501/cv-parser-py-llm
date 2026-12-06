"""Batch CV extraction with resumable local state and UTF-8 CSV export."""
import argparse
import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from .documents import extract_text
from .models import EducationResult
from .openai import IncompleteResponseError, PROMPT, extract_education
from .institutions import CATALOG_PATH, RESOLVER_VERSION

CSV_COLUMNS = ['filename', 'university', 'institution_raw', 'study_city', 'institution_resolution',
               'institution_evidence', 'degree_type', 'field_of_study', 'graduation_year',
               'graduation_grade', 'grade_evidence', 'status', 'evidence']
PIPELINE_VERSION = '3'


def configuration_hash():
    config = {'prompt': PROMPT, 'schema': EducationResult.model_json_schema(),
              'validation': 'schema-only', 'resolver': RESOLVER_VERSION, 'catalog_sha256': file_hash(CATALOG_PATH),
              'pdf_text': 'pdftotext-layout'}
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path, writer):
    """Write in the destination directory before atomically replacing a file."""
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=path.parent, delete=False) as file:
            name = file.name
            writer(file)
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def write_csv(path, records, failed_files=()):
    def write(file):
        writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for filename in sorted(set(records) | set(failed_files)):
            if filename in failed_files:
                writer.writerow({'filename': filename, 'status': 'FAILED'})
                continue
            record = records[filename]
            result = EducationResult.model_validate(record['result'])
            if not result.education:
                writer.writerow({'filename': filename})
            for qualification in result.education:
                writer.writerow({'filename': filename, **qualification.model_dump(mode='json')})
    atomic_write(path, write)


def save_state(path, records, failed_files=()):
    state = {'version': 1, 'records': records, 'failed_files': sorted(failed_files)}
    atomic_write(path, lambda file: json.dump(state, file, ensure_ascii=False, indent=2))


def run_batch(input_dir, output_path, model, client, use_ocr=True):
    input_dir, output_path = Path(input_dir), Path(output_path)
    if not input_dir.is_dir():
        raise ValueError('Input directory does not exist')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    state_path = output_path.with_name(output_path.name + '.state.json')
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding='utf-8'))
        if state.get('version') != 1 or not isinstance(state.get('records'), dict):
            raise ValueError('Unsupported or invalid state file')
        records = state['records']
        failed = state.get('failed_files', [])
        if not isinstance(failed, list) or any(not isinstance(name, str) for name in failed):
            raise ValueError('Invalid failed files in state')
        failed_files = set(failed)
    elif output_path.exists():
        raise ValueError('CSV exists without its state file; choose another output path')
    else:
        records = {}
        failed_files = set()
        # A failed first document (or an empty input) must still be resumable.
        save_state(state_path, records)
    # Regenerate the CSV on restart, including after interruption between writes.
    write_csv(output_path, records, failed_files)
    paths = sorted(path for path in input_dir.iterdir()
                   if path.is_file() and not path.is_symlink() and path.suffix.lower() in {'.pdf', '.txt'})
    # Remove results for deleted documents so the CSV reflects the current input.
    current_names = {path.name for path in paths}
    if any(name not in current_names for name in records) or failed_files - current_names:
        records = {name: record for name, record in records.items() if name in current_names}
        failed_files.intersection_update(current_names)
        save_state(state_path, records, failed_files)
        write_csv(output_path, records, failed_files)
    failures = 0
    config_hash = configuration_hash()
    for index, path in enumerate(paths, 1):
        try:
            digest = file_hash(path)
            signature = {'sha256': digest, 'model': model, 'ocr': use_ocr,
                         'pipeline': PIPELINE_VERSION, 'configuration_sha256': config_hash}
            previous = records.get(path.name)
            if previous and all(previous.get(key) == value for key, value in signature.items()):
                print(f'[{index}/{len(paths)}] Already completed; skipped')
                continue
            if previous:
                # Never leave outdated results in the CSV if reprocessing fails.
                del records[path.name]
                save_state(state_path, records, failed_files)
                write_csv(output_path, records, failed_files)
            print(f'[{index}/{len(paths)}] Processing')
            text = extract_text(path, use_ocr=use_ocr)
            if not text.strip():
                raise ValueError('No text could be extracted')
            result = extract_education(client, text, model)
            if file_hash(path) != digest:
                raise ValueError('Input file changed during processing')
            records[path.name] = {**signature, 'result': result.model_dump(mode='json')}
            failed_files.discard(path.name)
            save_state(state_path, records, failed_files)
            write_csv(output_path, records, failed_files)
        except Exception as exc:
            failures += 1
            records.pop(path.name, None)
            failed_files.add(path.name)
            save_state(state_path, records, failed_files)
            write_csv(output_path, records, failed_files)
            # Use fixed messages: exception details can contain CV text or secrets.
            if isinstance(exc, IncompleteResponseError):
                reason = 'model response incomplete, refused or unparseable'
            elif isinstance(exc, ValidationError):
                reason = 'response or saved data failed schema validation'
            else:
                reason = type(exc).__name__
            print(f'[{index}/{len(paths)}] Failed: {path.name} ({reason}); retry on the next run')
    print(f'Finished: {len(paths)} files, {failures} failed')
    return failures


def main():
    parser = argparse.ArgumentParser(description='Extract secondary and university education from PDF and text CVs.')
    parser.add_argument('-i', '--input-dir', type=Path, default=Path('raw_data/cv'))
    parser.add_argument('-o', '--output', type=Path, default=Path('raw_data/output/database/education.csv'))
    parser.add_argument('--model')
    parser.add_argument('--no-ocr', action='store_true', help='Use pdftotext directly for digital PDFs')
    parser.add_argument('--batch', action='store_true', help='Use the asynchronous OpenAI Batch API')
    parser.add_argument('--limit', type=int, help='Select the first N documents in filename order (Batch)')
    parser.add_argument('--prepare-only', action='store_true', help='Prepare Batch requests locally')
    parser.add_argument('--wait', action='store_true', help='Poll Batch jobs every 60 seconds until finished')
    parser.add_argument('--retry-failed', action='store_true', help='Create new Batch jobs for failed CVs')
    parser.add_argument('--reimport', action='store_true', help='Reimport downloaded Batch responses locally')
    args = parser.parse_args()
    args.model = args.model or os.environ.get('OPENAI_MODEL') or ('gpt-6-luna' if args.batch else 'gpt-4o-mini')
    if not args.batch and (args.limit is not None or args.prepare_only or args.wait or args.retry_failed or args.reimport):
        parser.error('These options require --batch')
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    if not args.prepare_only and not args.reimport and not os.environ.get('OPENAI_API_KEY'):
        parser.error('Set OPENAI_API_KEY in the environment')
    try:
        if args.batch:
            if args.reimport:
                from .remote_batch import reimport_saved
                return reimport_saved(args.output)
            from .remote_batch import run_remote
            return run_remote(args)
        from openai import OpenAI
        failures = run_batch(args.input_dir, args.output, args.model, OpenAI(), not args.no_ocr)
        return 1 if failures else 0
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(1, f'Cannot start batch ({type(exc).__name__}); check configuration and local files.\n')


if __name__ == '__main__':
    raise SystemExit(main())
