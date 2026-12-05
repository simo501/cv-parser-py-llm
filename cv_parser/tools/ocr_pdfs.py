"""OCR incrementale: riusa i risultati validi e riprova i fallimenti con --force-ocr."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def validate_pdf(path):
    """Verifica lettura e testo utile; non certifica la correttezza semantica dell'OCR."""
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError('PDF di output assente o vuoto')
    result = subprocess.run(
        ['pdftotext', '-enc', 'UTF-8', str(path), '-'],
        capture_output=True, timeout=90,
    )
    if result.returncode:
        raise ValueError('pdftotext non riesce a leggere il PDF')
    text = result.stdout.decode('utf-8', errors='replace')
    meaningful = re.sub(r'scanned (?:with|by) camscanner|camscanner|adobe scan', '', text,
                        flags=re.IGNORECASE)
    characters = sum(character.isalnum() for character in meaningful)
    if characters < 40:
        raise ValueError(f'Testo utile insufficiente: {characters} caratteri alfanumerici')
    pages = text.split('\f')
    if pages and not pages[-1].strip():
        pages.pop()
    return {'text_characters': characters, 'pages': len(pages),
            'pages_without_text': [i + 1 for i, page in enumerate(pages) if not page.strip()],
            'parser_warnings': result.stderr.decode('utf-8', errors='replace')}


def preserve_invalid(path, quarantine):
    """Conserva i vecchi risultati non validi, senza sovrascriverli."""
    if not path.exists():
        return
    target = quarantine / path.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target = quarantine / (path.stem + '_' + sha256(path)[:12] + path.suffix)
    if target.exists():
        # La stessa copia è già stata archiviata: conserva anche il percorso attuale.
        raise ValueError(f'Archivio già presente: {target}')
    path.rename(target)


def publish_forced(source, ready):
    """Una sola copia fisica quando possibile, disponibile anche nella cartella pronta."""
    ready.parent.mkdir(parents=True, exist_ok=True)
    if ready.exists():
        if sha256(source) == sha256(ready):
            return
        raise ValueError(f'Output pronto già esistente e diverso: {ready}')
    try:
        os.link(source, ready)
    except OSError:
        shutil.copy2(source, ready)


def update_failure_links(input_dir, failed_dir, failures):
    """Espone i soli originali falliti, senza duplicarli né modificarli."""
    failed_dir.mkdir(parents=True, exist_ok=True)
    failures = set(failures)
    for link in failed_dir.iterdir():
        if (link.is_symlink() and link.resolve().parent == input_dir.resolve()
                and link.name not in failures):
            link.unlink()
    for name in sorted(failures):
        source = (input_dir / name).resolve()
        link = failed_dir / name
        if link.is_symlink() and link.resolve() == source:
            continue
        if link.exists() or link.is_symlink():
            raise ValueError(f'Collegamento fallimenti già occupato: {link}')
        link.symlink_to(os.path.relpath(source, failed_dir.resolve()))


def ocr_attempt(source, destination, log_path, force, jobs, timeout):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # OCRmyPDF non deve mai lasciare un output parziale nella cartella pronta.
    with tempfile.TemporaryDirectory(prefix='cv-ocr-', dir=destination.parent) as directory:
        output = Path(directory) / source.name
        command = ['ocrmypdf', '-j', str(jobs), '-l', 'ita',
                   '--force-ocr' if force else '--skip-text',
                   '--rotate-pages', '--deskew', '--output-type', 'pdf', '--optimize', '0',
                   str(source), str(output)]
        with log_path.open('w', encoding='utf-8') as log:
            log.write(json.dumps(command) + '\n')
            log.flush()
            try:
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise ValueError(f'Tempo massimo superato: {timeout} secondi') from exc
        if result.returncode:
            raise ValueError(f'OCRmyPDF exit code {result.returncode}; vedi {log_path}')
        log_text = log_path.read_text(encoding='utf-8', errors='replace')
        if re.search(r'took too long|timed out|timeout.*skipping', log_text, re.IGNORECASE):
            raise ValueError(f'OCR di almeno una pagina saltato per timeout; vedi {log_path}')
        validation = validate_pdf(output)
        if destination.exists():
            raise ValueError(f'Output già esistente: {destination}')
        output.replace(destination)
        return validation


def process_pdf(source, ready_dir, forced_dir, quarantine_dir, logs_dir, broken_names, jobs, timeout,
                previous=None, repaired_dir=None):
    record = {'source': str(source), 'source_sha256': sha256(source), 'attempts': []}
    ready = ready_dir / source.name
    forced = forced_dir / source.name
    ocr_source = source
    if repaired_dir and (repaired_dir / source.name).is_file():
        ocr_source = repaired_dir / source.name
        record.update(ocr_source=str(ocr_source), source_kind='repaired_partial',
                      source_warning='Contenuto recuperato: completezza del CV non garantita')
    record['ocr_source_sha256'] = sha256(ocr_source) if ocr_source != source else record['source_sha256']
    source_changed = previous and (
        previous.get('source_sha256') != record['source_sha256']
        or (previous.get('ocr_source_sha256') is not None
            and previous['ocr_source_sha256'] != record['ocr_source_sha256']))
    if source_changed:
        preserve_invalid(ready, quarantine_dir / 'changed_source' / 'standard')
        preserve_invalid(forced, quarantine_dir / 'changed_source' / 'forced')
    elif previous:
        record['attempts'] = list(previous.get('attempts', []))
    record['previously_flagged'] = source.name in broken_names or bool(
        previous and previous.get('previously_flagged'))
    # Preferisci l'OCR forzato per i PDF già segnalati come problematici.
    if forced.exists():
        try:
            validation = validate_pdf(forced)
            if ready.exists() and sha256(ready) != sha256(forced):
                preserve_invalid(ready, quarantine_dir / 'superseded_standard')
            publish_forced(forced, ready)
            return {**record, 'status': 'existing_forced', 'ready': str(ready),
                    'forced': str(forced), 'validation': validation}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            record['attempts'].append({'mode': 'validate_existing_forced', 'error': str(exc)})
            preserve_invalid(forced, quarantine_dir / 'invalid_forced')
    if ready.exists():
        try:
            validation = validate_pdf(ready)
            if record['previously_flagged']:
                raise ValueError('PDF precedentemente segnalato come OCR problematico')
            return {**record, 'status': 'existing_standard', 'ready': str(ready),
                    'validation': validation}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            record['attempts'].append({'mode': 'validate_existing_standard', 'error': str(exc)})
            preserve_invalid(ready, quarantine_dir / 'invalid_standard')
    for force in ((True,) if record['previously_flagged'] else (False, True)):
        mode = 'forced' if force else 'standard'
        output = forced if force else ready
        log = logs_dir / mode / (source.stem + '.log')
        try:
            validation = ocr_attempt(ocr_source, output, log, force, jobs, timeout)
            record['attempts'].append({'mode': mode, 'success': True, 'log': str(log)})
            if force:
                publish_forced(forced, ready)
            return {**record, 'status': mode + '_success', 'ready': str(ready),
                    **({'forced': str(forced)} if force else {}), 'validation': validation}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            record['attempts'].append({'mode': mode, 'success': False,
                                       'error': str(exc), 'log': str(log)})
    return {**record, 'status': 'failed'}


def run_ocr(input_dir, ready_dir, forced_dir, quarantine_dir, report_dir, logs_dir,
            broken_dir=None, parallel=4, jobs=2, timeout=1200, limit=None, repaired_dir=None,
            failed_dir=None):
    if not input_dir.is_dir():
        raise ValueError(f'Cartella input inesistente: {input_dir}')
    if parallel < 1 or jobs < 1 or timeout < 1:
        raise ValueError('Parallelismo, processi e timeout devono essere positivi')
    directories = [input_dir, ready_dir, forced_dir, quarantine_dir]
    resolved = [path.resolve() for path in directories]
    if len(set(resolved)) != len(resolved):
        raise ValueError('Le cartelle di input, output e archivio devono essere diverse')
    for command in ('ocrmypdf', 'tesseract', 'pdftotext'):
        if not shutil.which(command):
            raise ValueError(f'Comando mancante: {command}')
    languages = subprocess.run(['tesseract', '--list-langs'], capture_output=True,
                               text=True, check=True).stdout.splitlines()
    if 'ita' not in languages:
        raise ValueError('Tesseract: lingua italiana non installata')
    for directory in (ready_dir, forced_dir, quarantine_dir, report_dir, logs_dir):
        directory.mkdir(parents=True, exist_ok=True)
    sources = sorted(path for path in input_dir.iterdir()
                     if path.is_file() and not path.is_symlink() and path.suffix.lower() == '.pdf')
    if limit is not None:
        if limit < 1:
            raise ValueError('Il limite deve essere positivo')
        sources = sources[:limit]
    broken_names = {path.name for path in broken_dir.glob('*.pdf')} if broken_dir else set()
    records = {}
    state = report_dir / 'state.json'
    if state.exists():
        previous = json.loads(state.read_text(encoding='utf-8'))
        if previous.get('input_dir') != str(input_dir.resolve()):
            raise ValueError('Lo stato appartiene a un altro input')
        records.update(previous.get('files', {}))

    def save():
        selected = {source.name: records[source.name] for source in sources if source.name in records}
        counts = dict(Counter(record['status'] for record in selected.values()))
        report = {'input_dir': str(input_dir.resolve()), 'total': len(sources),
                  'processed': len(selected), 'counts': counts, 'files': selected}
        write_json(state, report)
        return report

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {pool.submit(process_pdf, source, ready_dir, forced_dir, quarantine_dir,
                               logs_dir, broken_names, jobs, timeout, records.get(source.name),
                               repaired_dir): source for source in sources}
        for future in as_completed(futures):
            source = futures[future]
            try:
                record = future.result()
            except Exception as exc:
                record = {'source': str(source), 'status': 'failed', 'error': str(exc)}
            records[source.name] = record
            save()
            print(f'{source.name}: {record["status"]}', flush=True)
    report = save()
    failures = [name for name, record in report['files'].items() if record['status'] == 'failed']
    forced_names = [name for name, record in report['files'].items()
                    if record['status'] in ('forced_success', 'existing_forced')]
    standard_failures = [name for name, record in report['files'].items()
                         if record.get('previously_flagged')
                         or any(attempt.get('mode') == 'standard' and not attempt.get('success')
                                for attempt in record.get('attempts', []))]
    ready_names = [name for name, record in report['files'].items() if record['status'] != 'failed']
    partials = [name for name, record in report['files'].items()
                if record.get('source_kind') == 'repaired_partial' and record['status'] != 'failed']
    review = [name for name, record in report['files'].items()
              if record['status'] != 'failed' and (
                  record.get('source_kind') == 'repaired_partial'
                  or record.get('validation', {}).get('pages_without_text')
                  or record.get('validation', {}).get('parser_warnings'))]
    for name, names in [('failed_after_force.txt', failures), ('forced_success.txt', forced_names),
                        ('failed_standard.txt', standard_failures),
                        ('ready_for_pdf2text.txt', ready_names),
                        ('repaired_partial_sources.txt', partials), ('review_required.txt', review)]:
        (report_dir / name).write_text(''.join(filename + '\n' for filename in names), encoding='utf-8')
    if failed_dir is not None:
        update_failure_links(input_dir, failed_dir, failures)
    write_json(report_dir / 'summary.json', {
        'total_original_pdfs': len(sources), 'ready_for_pdf2text': len(ready_names),
        'forced_success': len(forced_names), 'failed_after_force': len(failures),
        'repaired_partial_sources_used': len(partials), 'review_required': len(review),
        'counts': report['counts'], 'ready_directory': str(ready_dir),
        'forced_directory': str(forced_dir),
        'failed_directory': str(failed_dir) if failed_dir else None,
        'note': 'Pronto indica leggibile e con testo: non certifica correttezza o completezza del contenuto.',
    })
    print(json.dumps(report['counts'], ensure_ascii=False), flush=True)
    return len(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input_dir', nargs='?', type=Path, default=Path('raw_data/cv'))
    parser.add_argument('--ready-dir', type=Path, default=Path('raw_data/ocr/ready_for_pdf2text'))
    parser.add_argument('--forced-dir', type=Path, default=Path('raw_data/ocr/forced_success'))
    parser.add_argument('--quarantine-dir', type=Path, default=Path('raw_data/ocr/rejected_outputs'))
    parser.add_argument('--failed-dir', type=Path, default=Path('raw_data/ocr/failed_after_force'))
    parser.add_argument('--report-dir', type=Path, default=Path('raw_data/output/reports/ocr'))
    parser.add_argument('--logs-dir', type=Path, default=Path('raw_data/output/logs/ocr'))
    parser.add_argument('--broken-dir', type=Path)
    parser.add_argument('--repaired-dir', type=Path, default=Path('raw_data/recovery/ocr_sources'),
                        help='Copie riparate con contenuto verificato; restano segnalate come parziali')
    parser.add_argument('--parallel', type=int, default=4)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--timeout', type=int, default=1200, help='Tempo massimo per PDF e tentativo')
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    try:
        failures = run_ocr(args.input_dir, args.ready_dir, args.forced_dir, args.quarantine_dir,
                           args.report_dir, args.logs_dir, args.broken_dir, args.parallel,
                           args.jobs, args.timeout, args.limit, args.repaired_dir, args.failed_dir)
        return bool(failures)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'Impossibile avviare OCR: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
