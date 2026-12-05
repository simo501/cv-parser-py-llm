import argparse
import os
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


def download(url, destination):
    """Download to a temporary file so interrupted transfers are not resumed as complete."""
    request = Request(url, headers={'User-Agent': 'cv-education-extractor/1.0'})
    temporary = None
    try:
        with urlopen(request, timeout=60) as response:
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
                temporary = Path(output.name)
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    output.write(chunk)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Download CVs, skipping files already present.')
    parser.add_argument('--links', type=Path, default=Path('raw_data/assets/cv_links.txt'))
    parser.add_argument('--output-folder', type=Path, default=Path('raw_data/cv'))
    args = parser.parse_args()
    try:
        lines = args.links.read_text(encoding='utf-8').splitlines()
        # Deduplicate URLs while keeping their original order.
        urls = list(dict.fromkeys(line.strip() for line in lines if line.strip()))
        args.output_folder.mkdir(parents=True, exist_ok=True)
        destinations = {}
        failures = []
        for url in urls:
            parsed = urlsplit(url)
            name = unquote(Path(parsed.path).name)
            valid_name = bool(name) and Path(name).name == name and name not in ('.', '..')
            if parsed.scheme not in ('http', 'https') or not parsed.netloc or not valid_name:
                failures.append((url, 'Invalid URL or filename'))
                continue
            destinations.setdefault(name.casefold(), []).append((url, name))
        # Check all names before downloading: conflicting URLs must not overwrite each other.
        for group in destinations.values():
            if len(group) > 1:
                failures.extend((url, 'Filename conflicts with another URL') for url, _ in group)
                continue
            url, name = group[0]
            destination = args.output_folder / name
            if destination.exists():
                print(f'Skipped (already exists): {name}')
                continue
            try:
                download(url, destination)
                print(f'Downloaded: {name}')
            except (OSError, ValueError, HTTPException) as exc:
                failures.append((url, str(exc)))
                print(f'Failed: {url}: {exc}')
        report = args.output_folder / 'download-errors.txt'
        if failures:
            error_lines = ''.join(f'{url}\t{error}\n' for url, error in failures)
            report.write_text(error_lines, encoding='utf-8')
            print(f'{len(failures)} downloads failed; see {report}')
            return 1
        report.unlink(missing_ok=True)
        print(f'Finished: {len(urls)} unique links, no failures.')
        return 0
    except OSError as exc:
        print(f'Error: {exc}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
