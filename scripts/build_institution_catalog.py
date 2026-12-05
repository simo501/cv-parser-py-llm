"""Build the municipality/course catalog from the public-domain MUR CSV downloads.

Download the three source files from the MUR Ufficio di Statistica:
  Atenei: https://dati-ustat.mur.gov.it/dataset/metadati/resource/820aefe6-0662-4656-84ec-d8859a2a3b7e
  Offerta Formativa 2001-2009: https://dati-ustat.mur.gov.it/dataset/metadati/resource/289d519b-8887-42db-bb47-3410eea5764b
  Offerta formativa 2010-2025: https://dati-ustat.mur.gov.it/dataset/metadati/resource/c0e63906-7190-4568-892b-0cf399f56071

Years in the output correspond to the first calendar year of an academic year.
The city is the location of the course, including courses on satellite campuses.
"""

import argparse
import csv
import gzip
import io
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile


DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "cv_parser/data/degree_sites.csv.gz"
OUTPUT_COLUMNS = ("city", "subject", "university", "first_year", "last_year", "identified")


def institution_key(name):
    # The course catalog sometimes omits spaces present in the official short name.
    return "".join(name.casefold().split())


def read_universities(path):
    names = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";"):
            short_name = row["NomeOperativo"].strip()
            full_name = row["NomeEsteso"].strip()
            if short_name and full_name:
                names[institution_key(short_name)].add(full_name)
    return names


def read_courses(path, year_column, city_column, subject_columns, universities, entries):
    with path.open(encoding="cp1252", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        for row in reader:
            year = int(row[year_column])
            city = " ".join(row[city_column].lower().split())
            short_name = row["Ateneo"].strip()
            subjects = {" ".join(row[column].lower().split()) for column in subject_columns}
            subjects.discard("")
            if not city or not short_name or not subjects:
                raise ValueError(f"{path}, line {reader.line_num}: incomplete course listing")

            full_names = universities.get(institution_key(short_name), set())
            identified = len(full_names) == 1
            # Keep unknown or conflicting names as candidates so they block a false unique match.
            name = next(iter(full_names)) if identified else short_name
            for subject in subjects:
                entries[city, subject, name, identified].add(year)


def year_ranges(years):
    ordered = sorted(years)
    start = end = ordered[0]
    for year in ordered[1:]:
        if year != end + 1:
            yield start, end
            start = year
        end = year
    yield start, end


def write_catalog(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with temporary_path.open("wb") as stream:
            with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as output:
                    writer = csv.writer(output, lineterminator="\n")
                    writer.writerow(OUTPUT_COLUMNS)
                    for (city, subject, name, identified), years in sorted(entries.items()):
                        for first_year, last_year in year_ranges(years):
                            writer.writerow((city, subject, name, first_year, last_year, int(identified)))
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--atenei", type=Path, required=True, help="MUR Atenei CSV")
    parser.add_argument("--courses-2001-2009", type=Path, required=True, help="MUR course offerings through 2009")
    parser.add_argument("--courses-2010-2025", type=Path, required=True, help="MUR course offerings from 2010")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    universities = read_universities(args.atenei)
    entries = defaultdict(set)
    read_courses(args.courses_2001_2009, "ANNO_VALIDITA", "COMUNE", ("DES", "NOME_CORSO"),
                 universities, entries)
    read_courses(args.courses_2010_2025, "ANNO", "SedeCorso_Comune", ("NomeClasse", "Corso"),
                 universities, entries)
    if not entries:
        parser.error("The source files contain no course offerings")
    write_catalog(args.output, entries)


if __name__ == "__main__":
    main()
