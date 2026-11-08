import argparse
import hashlib
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(65536), b''):
            digest.update(chunk)
    return digest.digest()


def main():
    parser = argparse.ArgumentParser(description='Find identical files; deletion requires --delete.')
    parser.add_argument('directory', type=Path)
    parser.add_argument('--delete', action='store_true', help='Delete duplicates after the first file')
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error(f'Not a directory: {args.directory}')
    seen = {}
    for path in sorted(args.directory.iterdir()):
        if not path.is_file() or path.is_symlink():
            continue
        digest = sha256(path)
        if digest in seen:
            print(f'{path} duplicates {seen[digest]}' + (' (deleted)' if args.delete else ''))
            if args.delete:
                path.unlink()
        else:
            seen[digest] = path


if __name__ == '__main__':
    main()
