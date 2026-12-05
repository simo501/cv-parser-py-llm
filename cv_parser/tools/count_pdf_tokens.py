"""Count PDF request input tokens without generating education responses."""
import argparse
import base64
import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

from ..batch import atomic_write, file_hash
from ..models import EducationResult
from ..openai import PROMPT


def response_format():
    """Make all fields required, including nullable fields with local defaults.

    This mirrors the strict Structured Outputs schema used by responses.parse.
    Local defaults keep old saved results readable but are not API schema defaults.
    """
    schema = deepcopy(EducationResult.model_json_schema())

    def make_strict(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if node.get('type') == 'object':
                node['additionalProperties'] = False
                node['required'] = list(node.get('properties', {}))
            for value in node.values():
                make_strict(value)
        elif isinstance(node, list):
            for value in node:
                make_strict(value)

    make_strict(schema)
    return {'format': {'type': 'json_schema', 'name': 'EducationResult',
                       'strict': True, 'schema': schema}}


def pdf_request(path, model, detail):
    data = path.read_bytes()
    if len(data) >= 50_000_000:
        raise ValueError('PDF exceeds the supported request size')
    encoded = base64.b64encode(data).decode('ascii')
    return {
        'model': model,
        'input': [
            {'role': 'system', 'content': PROMPT},
            {'role': 'user', 'content': [
                {'type': 'input_file', 'filename': 'document.pdf',
                 'file_data': 'data:application/pdf;base64,' + encoded, 'detail': detail},
            ]},
        ],
        'text': response_format(),
    }


def count_directory(client, input_dir, output, model='gpt-6.1-sol', detail='high', limit=None):
    input_dir, output = Path(input_dir), Path(output)
    if not input_dir.is_dir():
        raise ValueError('Input directory does not exist')
    if limit is not None and limit < 1:
        raise ValueError('Limit must be positive')
    config = {'model': model, 'detail': detail, 'prompt': PROMPT, 'text': response_format()}
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    if output.exists():
        report = json.loads(output.read_text(encoding='utf-8'))
        if (report.get('configuration_sha256') != config_hash
                or report.get('input_dir') != str(input_dir.resolve())):
            raise ValueError('Report belongs to another configuration or input directory; choose another output')
        records = report['files']
    else:
        records = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    paths = sorted(path for path in input_dir.iterdir()
                   if path.is_file() and not path.is_symlink() and path.suffix.lower() == '.pdf')
    paths = paths[:limit] if limit is not None else paths
    selected = {}
    total_tokens = 0
    successful = failed = 0
    for index, path in enumerate(paths, 1):
        try:
            digest = file_hash(path)
            previous = records.get(path.name, {})
            if previous.get('sha256') == digest and previous.get('status') == 'COMPLETED':
                record = previous
                label = 'cached'
            else:
                result = client.responses.input_tokens.count(**pdf_request(path, model, detail))
                if type(result.input_tokens) is not int or result.input_tokens < 0:
                    raise ValueError('Invalid token count')
                if file_hash(path) != digest:
                    raise ValueError('PDF changed during counting')
                record = {'sha256': digest, 'status': 'COMPLETED', 'input_tokens': result.input_tokens}
                label = 'counted'
            successful += 1
            total_tokens += record['input_tokens']
            print(f'[{index}/{len(paths)}] {label}: {record["input_tokens"]} input tokens')
        except Exception as exc:
            failed += 1
            # API errors can include document text: persist only the error class.
            record = {'status': 'FAILED', 'error_type': type(exc).__name__}
            print(f'[{index}/{len(paths)}] Failed: {path.name} ({type(exc).__name__})')
        records[path.name] = record
        selected[path.name] = record
        report = {
            'version': 1, 'input_dir': str(input_dir.resolve()),
            'model': model, 'detail': detail, 'configuration_sha256': config_hash,
            'selected_files': list(selected), 'total_input_tokens': total_tokens,
            'successful': successful, 'failed': failed, 'files': records,
        }
        atomic_write(output, lambda file: json.dump(report, file, ensure_ascii=False, indent=2))
    if not paths:
        raise ValueError('No PDF files found')
    print(f'Total: {total_tokens:,} input tokens; {successful} counted, {failed} failed')
    print(f'Report: {output}')
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-i', '--input-dir', type=Path, default=Path('raw_data/cv'))
    parser.add_argument('-o', '--output', type=Path, default=Path('raw_data/output/reports/tokens/pdf_tokens.json'))
    parser.add_argument('--model', default='gpt-6.1-sol')
    parser.add_argument('--detail', choices=['auto', 'low', 'high'], default='high')
    parser.add_argument('--limit', type=int, help='Count only the first N PDFs in filename order')
    args = parser.parse_args()
    if not os.environ.get('OPENAI_API_KEY'):
        parser.error('Set OPENAI_API_KEY in the environment')
    try:
        from openai import OpenAI
        client = OpenAI()
        if not hasattr(client.responses, 'input_tokens'):
            parser.error('Upgrade the SDK: python -m pip install --upgrade openai')
        return int(bool(count_directory(client, args.input_dir, args.output, args.model, args.detail, args.limit)))
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(1, f'Cannot count tokens ({type(exc).__name__}): check input, configuration and report compatibility.\n')


if __name__ == '__main__':
    raise SystemExit(main())
