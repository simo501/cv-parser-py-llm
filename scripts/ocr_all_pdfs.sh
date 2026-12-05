#!/bin/sh
set -eu

input_dir=${1:-"raw_data/cv"}
output_dir=${2:-"raw_data/ocr/ready_for_pdf2text"}
parallel_pdfs=${3:-4}
jobs_per_pdf=${4:-2}

# Prefer the project environment when the caller has not selected Python.
if [ -n "${PYTHON:-}" ]; then
    python_command=$PYTHON
elif [ -x .venv/bin/python ]; then
    python_command=.venv/bin/python
else
    python_command=python3
fi

exec "$python_command" -m cv_parser.tools.ocr_pdfs "$input_dir" \
    --ready-dir "$output_dir" --parallel "$parallel_pdfs" --jobs "$jobs_per_pdf"
