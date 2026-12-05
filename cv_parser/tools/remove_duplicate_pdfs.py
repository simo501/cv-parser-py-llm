"""Trova PDF duplicati ignorando metadati Info, XMP e identificativo del file."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import sys

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject


def remove_xmp_metadata(root):
    """Rimuove i riferimenti XMP anche da pagine e risorse, gestendo i cicli."""
    pending = [root]
    visited = set()
    while pending:
        obj = pending.pop()
        if isinstance(obj, IndirectObject):
            obj = obj.get_object()
        if id(obj) in visited:
            continue
        visited.add(id(obj))
        if isinstance(obj, DictionaryObject):
            obj.pop('/Metadata', None)
            pending.extend(obj.values())
        elif isinstance(obj, ArrayObject):
            pending.extend(obj)


def pdf_sha256(path):
    """Hash della riscrittura in memoria; il file originale resta invariato."""
    with path.open('rb') as source:
        reader = PdfReader(source, strict=True)
        if reader.is_encrypted:
            raise ValueError('PDF cifrato')
        reader.trailer.pop('/Info', None)
        reader.trailer.pop('/ID', None)
        remove_xmp_metadata(reader.trailer['/Root'])
        writer = PdfWriter(clone_from=reader)
        writer.metadata = None
        with BytesIO() as normalized:
            writer.write(normalized)
            return hashlib.sha256(normalized.getbuffer()).hexdigest()


def remove_duplicates(directory, delete=False):
    seen = {}
    duplicates = errors = checked = 0
    for path in sorted(directory.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() != '.pdf':
            continue
        try:
            digest = pdf_sha256(path)
        except Exception as exc:
            # Un PDF problematico non deve interrompere l'analisi degli altri.
            print(f'Saltato {path}: {exc}', file=sys.stderr)
            errors += 1
            continue
        checked += 1
        if digest not in seen:
            seen[digest] = path
            continue
        duplicates += 1
        print(f'{path} = {seen[digest]} (SHA-256: {digest})')
        if delete:
            try:
                path.unlink()
            except OSError as exc:
                print(f'Impossibile eliminare {path}: {exc}', file=sys.stderr)
                errors += 1
                continue
            print(f'Eliminato: {path}')
    print(f'PDF controllati: {checked}; duplicati: {duplicates}; errori: {errors}')
    return bool(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Cartella PDF (non ricorsiva)')
    parser.add_argument('--delete', action='store_true', help='Elimina le copie dopo la prima in ordine alfabetico')
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error(f'Cartella non valida: {args.directory}')
    return remove_duplicates(args.directory, delete=args.delete)


if __name__ == '__main__':
    raise SystemExit(main())
