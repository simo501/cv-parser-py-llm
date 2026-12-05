"""Consolida le righe identiche estratte da copie identiche dello stesso CV."""

import argparse
import csv
import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path


PERSON_PATTERN = re.compile(r'^\d+_\d+_\d+_(.+)_\d{8}_cv\.txt$', re.IGNORECASE)
DISPLAY_PERSON_PATTERN = re.compile(r'^\d+_\d+_(?:\d+_)?(.+)_\d{8}_cv\.txt$', re.IGNORECASE)
REQUIRED_COLUMNS = ('filename', 'university', 'degree_type', 'field_of_study',
                    'graduation_year', 'status', 'evidence')


def pdf_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as pdf:
        for chunk in iter(lambda: pdf.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def consolidate(input_path, output_path, pdf_dir):
    if input_path.resolve() == output_path.resolve():
        raise ValueError('Il CSV di destinazione deve essere diverso da quello di origine')
    with input_path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        if not columns or any(column not in columns for column in REQUIRED_COLUMNS):
            raise ValueError('Il CSV non contiene tutte le colonne richieste')
        if any(column in columns for column in ('source_files', 'persona', 'pdf_diversi')) or len(set(columns)) != len(columns):
            raise ValueError('Il CSV contiene intestazioni duplicate o colonne riservate')
        rows = list(reader)
    if any(None in row or not row['filename'] for row in rows):
        raise ValueError('Il CSV contiene righe non valide o nomi file vuoti')

    by_file = defaultdict(list)
    for row in rows:
        by_file[row['filename']].append(row)

    groups = defaultdict(list)
    person_hashes = defaultdict(set)
    for filename in by_file:
        match = DISPLAY_PERSON_PATTERN.fullmatch(filename)
        pdf_path = pdf_dir / (Path(filename).stem + '.pdf')
        if match and pdf_path.is_file():
            person_hashes[match.group(1).casefold()].add(pdf_hash(pdf_path))
    missing = []
    for filename in sorted(by_file):
        # A name alone is not enough to prove two people are the same person.
        match = PERSON_PATTERN.fullmatch(filename)
        pdf_path = pdf_dir / (Path(filename).stem + '.pdf')
        if match and pdf_path.is_file():
            key = ('pdf', match.group(1).casefold(), pdf_hash(pdf_path))
        else:
            key = ('file', filename)
            if not pdf_path.is_file():
                missing.append(filename)
        groups[key].append(filename)

    value_columns = [column for column in columns if column != 'filename']
    result = []
    for filenames in groups.values():
        # Keep the largest multiplicity found in one file: two identical rows
        # can describe two separate degrees explicitly mentioned in that CV.
        occurrences = defaultdict(dict)
        for filename in filenames:
            counts = Counter(tuple(row[column] for column in value_columns)
                             for row in by_file[filename])
            for values, count in counts.items():
                occurrences[values][filename] = count
        for values, counts in occurrences.items():
            for index in range(max(counts.values())):
                sources = [name for name in filenames if counts.get(name, 0) > index]
                row = dict(zip(value_columns, values))
                row['filename'] = sources[0]
                match = DISPLAY_PERSON_PATTERN.fullmatch(sources[0])
                row['persona'] = match.group(1).replace('_', ' ').title() if match else ''
                row['pdf_diversi'] = ('SI' if len(person_hashes[match.group(1).casefold()]) > 1 else 'NO') if match else ''
                row['source_files'] = ' | '.join(sources)
                result.append(row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open('x', encoding='utf-8', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=['persona', 'pdf_diversi'] + columns + ['source_files'])
        writer.writeheader()
        writer.writerows(result)
    print(f'Righe: {len(rows)} -> {len(result)}; rimosse: {len(rows) - len(result)}')
    print(f'File nel CSV: {len(by_file)}; gruppi di CV: {len(groups)}')
    print(f'PDF mancanti: {len(missing)}; conservati separatamente')
    print(f'Creato: {output_path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('raw_data/output/database/cv_con_licei_master.csv'))
    parser.add_argument('--output', type=Path, default=Path('raw_data/output/database/cv_con_licei_master_senza_duplicati.csv'))
    parser.add_argument('--pdf-dir', type=Path, default=Path('raw_data/cv'))
    args = parser.parse_args()
    consolidate(args.input, args.output, args.pdf_dir)


if __name__ == '__main__':
    main()
