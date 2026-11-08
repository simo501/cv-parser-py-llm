import argparse
import hashlib
import json
import re
from pathlib import Path

from models_database import BodyUtenti, BodyUtenteUniversita, Universita, UtenteUniversita


def clean_value(value):
    """Normalize common placeholders in a model response to an empty field."""
    value = value.strip().strip('*_ `').strip()
    if value.casefold().strip('. -') in {
        '', '-', 'n/a', 'na', 'none', 'null', 'sconosciuto', 'sconosciuta',
        'non specificato', 'non specificata', 'non indicato', 'non indicata',
        'non disponibile', 'non presente', 'nessuno', 'nessuna',
    }:
        return ''
    return value


def ollama_response_parser(response):
    """Read the supported Italian labels without assuming their order."""
    aliases = {
        'università': 'nome', 'universita': 'nome', 'ateneo': 'nome',
        'corso di laurea': 'corso', 'corso': 'corso', 'laurea': 'corso',
        'voto di laurea': 'voto', 'voto': 'voto',
    }
    fields = {}
    for line in response.splitlines():
        line = re.sub(r'^\s*(?:[-*•]\s*|\d+[.)]\s*)', '', line)
        label, separator, value = line.partition(':')
        key = aliases.get(label.strip().strip('*_ `').strip().casefold())
        if separator and key:
            fields[key] = clean_value(value)
    return fields.get('nome', ''), fields.get('corso', ''), fields.get('voto', '')


def atomic_json(path, data):
    """Replace a JSON file only after its complete contents have been written."""
    temporary = path.with_name(path.name + '.tmp')
    try:
        temporary.write_text(json.dumps(data, indent=4, ensure_ascii=False) + '\n', encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def build_json(input_json_path, output_json_path, model='universities-finder'):
    """Extract university records and resume from completed people if needed."""
    from ollama import chat

    input_path, output_path = Path(input_json_path), Path(output_json_path)
    if input_path.resolve() == output_path.resolve():
        raise ValueError('Input and output must be different files')
    input_bytes = input_path.read_bytes()
    source = BodyUtenti.model_validate_json(input_bytes)
    # A checkpoint is safe to resume only with the same input and model.
    fingerprint = hashlib.sha256(b'education-context-v2\0' + input_bytes + b'\0' + model.encode('utf-8')).hexdigest()
    checkpoint_path = output_path.with_name(output_path.name + '.checkpoint')
    users = []
    if checkpoint_path.exists():
        checkpoint = json.loads(checkpoint_path.read_text(encoding='utf-8'))
        if checkpoint.get('fingerprint') != fingerprint:
            raise ValueError(
                f'Checkpoint does not match input or model: {checkpoint_path}. '
                'Choose another output or remove the checkpoint.'
            )
        users = BodyUtenteUniversita.model_validate({'utenti': checkpoint['utenti']}).utenti
        if len(users) > len(source.utenti):
            raise ValueError('Checkpoint contains more users than the input')
        print(f'Resuming from {len(users)}/{len(source.utenti)} people')
    elif output_path.exists():
        raise ValueError(f'Output already exists: {output_path}. Choose another output path.')

    for index in range(len(users), len(source.utenti)):
        user = source.utenti[index]
        print(f'Analyzing {user.nome} ({index + 1}/{len(source.utenti)})')
        universities = []
        for occurrence in user.occorrenze:
            response = chat(
                model=model,
                messages=[{'role': 'user', 'content': occurrence.testo}],
                stream=False,
            )
            name, course, mark = ollama_response_parser(response.message.content)
            if name and course:
                university = Universita(nome=name, corso=course, voto=mark)
                if university not in universities:
                    universities.append(university)
            else:
                print(f'  Could not parse response: {response.message.content!r}')
        users.append(UtenteUniversita(nome=user.nome, universita=universities))
        # A person is checkpointed only after all their occurrences succeed.
        checkpoint = {
            'fingerprint': fingerprint,
            'utenti': [user.model_dump() for user in users],
        }
        atomic_json(checkpoint_path, checkpoint)
    atomic_json(output_path, BodyUtenteUniversita(utenti=users).model_dump())
    checkpoint_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Extract university information with an Ollama model.')
    parser.add_argument('--input-json', '-i', required=True)
    parser.add_argument('--output-json', '-ojson', required=True)
    parser.add_argument('--model', default='universities-finder')
    args = parser.parse_args()
    try:
        build_json(args.input_json, args.output_json, args.model)
    except Exception as exc:
        parser.exit(1, f'Error: {exc}\nCompleted people remain in the checkpoint, if one was created.\n')


if __name__ == '__main__':
    main()
