import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def convert_pdf(path, output_dir):
    """Return an error message on failure, or None on success."""
    output = output_dir / (path.stem + '.txt')
    try:
        result = subprocess.run(
            ['pdftotext', '-layout', '-enc', 'UTF-8', str(path), str(output)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return f'{path}: {exc}'
    if result.returncode:
        return f'{path}: {result.stderr.strip() or "pdftotext failed"}'
    return None


def main():
    parser = argparse.ArgumentParser(description='Convert PDF files to text using pdftotext.')
    parser.add_argument('-i', '--input-folder', type=Path, default=Path('raw_data/ocr/ready_for_pdf2text'))
    parser.add_argument('-o', '--output-folder', type=Path, default=Path('raw_data/ready text'))
    parser.add_argument('-j', '--jobs', type=int, default=4)
    args = parser.parse_args()
    if not args.input_folder.is_dir() or args.jobs < 1:
        parser.error('Input folder must exist and jobs must be positive')
    args.output_folder.mkdir(parents=True, exist_ok=True)
    files = sorted(
        path for path in args.input_folder.iterdir()
        if path.is_file() and path.suffix.lower() == '.pdf'
    )
    # Validate every output before starting parallel conversions.
    outputs = {}
    for path in files:
        key = (path.stem + '.txt').casefold()
        if key in outputs:
            parser.error(f'PDFs produce the same output name: {outputs[key]} and {path}')
        outputs[key] = path
        output_path = args.output_folder / (path.stem + '.txt')
        if output_path.exists():
            parser.error(f'Output already exists: {output_path}')
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        results = executor.map(lambda path: convert_pdf(path, args.output_folder), files)
        errors = [error for error in results if error]
    for error in errors:
        print(error)
    print(f'{len(files) - len(errors)}/{len(files)} PDFs converted.')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
