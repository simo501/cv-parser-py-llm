#!/bin/sh
set -eu

input_dir=${1:-"raw_data/cv"}
output_dir=${2:-"raw_data/ocr pdfs"}
parallel_pdfs=${3:-4}
jobs_per_pdf=${4:-2}

for value in "$parallel_pdfs" "$jobs_per_pdf"; do
    case "$value" in
        *[!0-9]*|'') echo "Parallelism must be a positive integer: $value" >&2; exit 1 ;;
    esac
    case "$value" in
        *[1-9]*) ;;
        *) echo "Parallelism must be a positive integer: $value" >&2; exit 1 ;;
    esac
done

if [ ! -d "$input_dir" ]; then
    echo "Input directory does not exist: $input_dir" >&2
    exit 1
fi

for command_name in ocrmypdf tesseract; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
        echo "Required command not found: $command_name" >&2
        exit 1
    fi
done

# OCRmyPDF uses Tesseract's installed language data.
if ! tesseract --list-langs 2>/dev/null | grep -qx 'ita'; then
    echo "Tesseract's Italian language data (ita) is not installed." >&2
    exit 1
fi

mkdir -p "$output_dir"

# Build the list before starting workers, so an empty folder starts no processes.
set --
for pdf in "$input_dir"/*.[pP][dD][fF]; do
    [ -f "$pdf" ] || continue
    set -- "$@" "$pdf"
done
if [ "$#" -eq 0 ]; then
    echo "No PDF files found in: $input_dir"
    exit 0
fi

# NUL delimiters preserve spaces and other special characters in file names.
# xargs reports a failure if any OCRmyPDF worker fails.
printf '%s\0' "$@" | xargs -0 -n 1 -P "$parallel_pdfs" sh -c '
    output_dir=$1
    jobs_per_pdf=$2
    pdf=$3
    echo "Processing: $pdf"
    ocrmypdf -j "$jobs_per_pdf" -l ita --skip-text --rotate-pages --deskew \
        "$pdf" "$output_dir/$(basename "$pdf")" || {
        echo "OCR failed: $pdf" >&2
        exit 1
    }
' sh "$output_dir" "$jobs_per_pdf"
