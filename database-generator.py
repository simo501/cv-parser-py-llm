import argparse
import json
import re
from pathlib import Path

from document_text import extract_text
from models_database import BodyUtenti, Occorrenza, UtenteOccorrenze

EDUCATION_KEYWORDS = (
    'universit', 'laure', 'ateneo', 'politecnico', 'facolt', 'dottorat',
    'master', 'liceo', 'diploma', 'istruzione', 'formazione', 'titolo di studio',
)
EDUCATION_HEADINGS = {
    'formazione', 'istruzione', 'istruzione e formazione',
    'formazione e istruzione', 'titoli di studio', 'titolo di studio',
    'formazione accademica', 'education', 'education and training',
}
OTHER_HEADINGS = {
    'esperienza professionale', 'esperienze professionali', 'esperienza lavorativa',
    'esperienze lavorative', 'esperienza', 'lavoro', 'competenze',
    'competenze professionali', 'competenze personali', 'lingue',
    'informazioni personali', 'dati personali', 'interessi', 'pubblicazioni',
    'professional experience', 'work experience', 'skills', 'languages',
}


def heading(line):
    """Recognize standalone headings, not similar words inside sentences."""
    return line.strip().strip(':').strip().casefold()


def education_sections(text):
    """Keep recognized education sections up to the next known section heading."""
    sections = []
    current = None
    for line in text.splitlines(keepends=True):
        title = heading(line)
        if title in EDUCATION_HEADINGS:
            if current:
                sections.append(''.join(current).strip())
            current = [line]
        elif title in OTHER_HEADINGS and current is not None:
            sections.append(''.join(current).strip())
            current = None
        elif current is not None:
            current.append(line)
    if current:
        sections.append(''.join(current).strip())
    return sections


def select_education_text(text, keywords=EDUCATION_KEYWORDS, context_words=30):
    """Prefer sections, then merged keyword windows, then the complete CV."""
    if not text.strip():
        return []
    sections = education_sections(text)
    if sections:
        return [Occorrenza(parola='sezione', testo=section) for section in sections]

    words = list(re.finditer(r'\b\w+\b', text))
    intervals = []
    for keyword in keywords:
        # Keyword prefixes also cover common OCR and inflection variants.
        parts = keyword.casefold().split()
        for index in range(len(words) - len(parts) + 1):
            if all(words[index + offset].group().casefold().startswith(part)
                   for offset, part in enumerate(parts)):
                intervals.append((max(0, index - context_words),
                                  min(len(words), index + len(parts) + context_words)))
    if not intervals:
        return [Occorrenza(parola='testo_completo', testo=text)]

    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return [Occorrenza(parola='contesto', testo=text[words[start].start():words[end - 1].end()])
            for start, end in merged]


def parse_filename(filename):
    """Use the file stem as the person's label without guessing its format."""
    return Path(filename).stem.replace('_', ' ').strip()


def word_with_context(text, keywords, words_before=30, words_after=30):
    """Find keyword prefixes and retain the original text around each match."""
    words = list(re.finditer(r'\b\w+\b', text))
    occurrences = []
    for index, word in enumerate(words):
        for keyword in keywords:
            # The prefix "universit" matches both accented and truncated forms.
            if word.group().casefold().startswith(keyword.casefold()):
                start = max(0, index - words_before)
                end = min(len(words), index + words_after + 1)
                context = text[words[start].start():words[end - 1].end()]
                occurrences.append(Occorrenza(parola=keyword, testo=context))
    return occurrences


def dump_by_keywords(input_folder, keywords, output_file):
    folder = Path(input_folder)
    if not folder.is_dir():
        raise ValueError(f'Input folder does not exist or is not a directory: {folder}')
    files = sorted(
        path for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() == '.txt' and not path.name.startswith('.')
    )
    users = []
    for path in files:
        text = extract_text(path)
        occurrences = select_education_text(text, keywords)
        users.append(UtenteOccorrenze(nome=parse_filename(path.name), occorrenze=occurrences))
    database = BodyUtenti(utenti=users).model_dump()
    Path(output_file).write_text(
        json.dumps(database, indent=4, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    print(f'{len(files)} files analyzed. Output: {output_file}')


def main():
    parser = argparse.ArgumentParser(description='Extract education-related context from text files.')
    parser.add_argument('--input-folder', '-i', required=True)
    parser.add_argument('--output-json', '-ojson', required=True)
    args = parser.parse_args()
    try:
        dump_by_keywords(args.input_folder, EDUCATION_KEYWORDS, args.output_json)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
