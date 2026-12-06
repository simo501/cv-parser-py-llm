"""Resolve indirect study locations against the national MUR degree catalogue."""

import csv
import gzip
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .models import DegreeType, InstitutionResolution


CATALOG_PATH = Path(__file__).with_name('data') / 'degree_sites.csv.gz'
RESOLVER_VERSION = '2'
CATALOG_DEGREES = {
    DegreeType.LAUREA_INDEFINITO, DegreeType.LAUREA_TRIENNALE,
    DegreeType.LAUREA_MAGISTRALE, DegreeType.LAUREA_MAGISTRALE_CICLO_UNICO,
}
SUBUNIT_WORDS = {'facolta', 'dipartimento', 'faculty', 'department', 'campus', 'sede', 'polo'}


def search_key(text):
    decomposed = unicodedata.normalize('NFKD', text.casefold())
    letters = ''.join(char for char in decomposed if not unicodedata.combining(char))
    return ' '.join(re.findall(r'[^\W_]+', letters))


@lru_cache(maxsize=1)
def degree_sites():
    by_city = defaultdict(lambda: defaultdict(list))
    bilingual = {}
    with gzip.open(CATALOG_PATH, 'rt', encoding='utf-8', newline='') as source:
        for row in csv.DictReader(source):
            # Older lists also give bilingual municipality names separated by " - ".
            city = search_key(row['city'].split(' - ')[0])
            if ' - ' in row['city']:
                bilingual[search_key(row['city'])] = city
            entries = by_city[city][search_key(row['subject'])]
            entries.append((row['university'], row['identified'] == '1',
                            int(row['first_year']), int(row['last_year'])))
    for label, city in bilingual.items():
        by_city[label] = by_city[city]
    return by_city


def is_indirect_designation(raw, city):
    designation = search_key(raw)
    words = designation.split()
    if not words:
        return False
    return (words[0] in SUBUNIT_WORDS or designation in degree_sites()
            or bool(city and designation == search_key(city)))


def resolve_institution(qualification):
    """Return a catalogue name only for a unique, documented course/site match."""
    if (qualification.degree_type not in CATALOG_DEGREES or not qualification.field_of_study
            or not qualification.study_city):
        return None
    subject = search_key(qualification.field_of_study)
    city = search_key(qualification.study_city)
    sites = degree_sites()
    courses = sites.get(city)
    if not courses or city == 'comune estero':
        return None
    # A shorter subject may be the start of several programme names. All such
    # universities compete, even if only one calls its course exactly that.
    candidates = set()
    attested = False
    year = qualification.graduation_year
    for name, entries in courses.items():
        if name != subject and not name.startswith(subject + ' '):
            continue
        direct_match = name == subject or name.startswith(subject + ' e ')
        for university, identified, first, last in entries:
            # MUR uses the starting year of the academic year; a calendar
            # graduation year can overlap two academic years.
            if year is not None and not first <= year <= last + 1:
                continue
            candidates.add(university)
            if identified and direct_match:
                attested = True
    if attested and len(candidates) == 1:
        return candidates.pop()
    return None


def enrich_institution(qualification):
    """Associate indirect designations without rejecting the model's record."""
    if qualification.institution_resolution == 'explicit':
        return
    if qualification.institution_raw is None and qualification.study_city is None:
        return
    try:
        university = resolve_institution(qualification)
    except (OSError, ValueError, TypeError, KeyError):
        university = None
    qualification.university = university
    qualification.institution_resolution = (InstitutionResolution.RESOLVED if university
                                              else InstitutionResolution.AMBIGUOUS)
