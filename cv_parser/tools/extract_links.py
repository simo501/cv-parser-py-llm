import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE_URL = 'https://dait.interno.gov.it/documenti/trasparenza/POLITICHE_20220925'
# Gli stessi sei dataset caricati dalla pagina DAIT delle elezioni politiche 2022.
SECTIONS = (
    ('CAMERA_ITALIA_20220925_pluri', 'Camera Italia plurinominale', 'pluri'),
    ('CAMERA_ITALIA_20220925_uni', 'Camera Italia uninominale', 'uni'),
    ('CAMERA_ESTERO_20220925', 'Camera Estero', 'estero'),
    ('SENATO_ITALIA_20220925_pluri', 'Senato Italia plurinominale', 'pluri'),
    ('SENATO_ITALIA_20220925_uni', 'Senato Italia uninominale', 'uni'),
    ('SENATO_ESTERO_20220925', 'Senato Estero', 'estero'),
)


def write_links(links, output_path):
    """Sostituisce l'output solo dopo aver scritto l'intera lista."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                         dir=output_path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.writelines(link + '\n' for link in links)
        os.replace(temporary, output_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def fetch_json(url):
    request = Request(url, headers={'User-Agent': 'cv-education-extractor/1.0'})
    with urlopen(request, timeout=60) as response:
        return json.load(response)


def section_links(data, directory, kind):
    """Ricostruisce i percorsi come dima-listacandidati.js del sito DAIT."""
    if data['metadata']['dir'] != directory:
        raise ValueError(f'Dataset inatteso: {directory}')
    candidates = data['candidati']
    if not isinstance(candidates, list) or not candidates:
        raise ValueError(f'Elenco candidati vuoto o non valido: {directory}')
    links = []
    for candidate in candidates:
        files = candidate['e_file']
        if files is None:
            continue
        if not isinstance(files, list):
            raise ValueError('Elenco documenti non valido')
        for document in files:
            if document['tp_doc'] != 'CV' or not document['f_doc']:
                continue
            if kind == 'uni':
                parent = candidate['cod_ente_p2']
                if parent == 'NA1':  # Eccezione usata dal sito per alcuni collegi.
                    parent = candidate['cod_ente_p']
                parts = [parent, candidate['cod_ente'], candidate['cod_cand']]
            else:
                parts = [candidate['cod_ente'], candidate['cod_lista'], candidate['cod_cand']]
                if kind == 'pluri':
                    parts.insert(0, candidate['cod_ente_p'])
            parts.append(document['f_doc'])
            if any(part is None or str(part) == '' for part in parts):
                raise ValueError('Percorso CV incompleto')
            relative = '/'.join(quote(str(part), safe='') for part in parts)
            links.append(f'{BASE_URL}/{directory}/candidati/{relative}')
    return links


def extract_site_links(output_path):
    links = []
    for section, label, kind in SECTIONS:
        directory = section.rsplit('_', 1)[0] if kind != 'estero' else section
        url = f'{BASE_URL}/{directory}/{section}.json'
        try:
            data = fetch_json(url)
            found = section_links(data, directory, kind)
        except (OSError, ValueError, KeyError, TypeError, HTTPException) as exc:
            raise ValueError(f'{label}: {exc}. Output non aggiornato.') from exc
        print(f'{label}: {len(data["candidati"])} candidati, {len(found)} link CV')
        links.extend(found)
    unique = list(dict.fromkeys(links))
    write_links(unique, output_path)
    print(f'Estratti {len(unique)} link unici dalle 6 sezioni; '
          f'{len(links) - len(unique)} ripetizioni escluse. File: {output_path}')
    return unique


def main():
    parser = argparse.ArgumentParser(description='Estrae i link CV dalle sei sezioni DAIT politiche 2022.')
    parser.add_argument('-o', '--output-links', type=Path, default=Path('raw_data/assets/cv_links.txt'))
    args = parser.parse_args()
    try:
        extract_site_links(args.output_links)
    except (OSError, ValueError, HTTPException) as exc:
        print(f'Errore: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
