"""Structured education output for the OpenAI pipeline."""
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict


class DegreeType(str, Enum):
    LICEO = 'LICEO'
    DIPLOMA_SCUOLA_SUPERIORE = 'DIPLOMA_SCUOLA_SUPERIORE'
    LAUREA_INDEFINITO = 'LAUREA_INDEFINITO'
    MASTER = 'MASTER'
    LAUREA_TRIENNALE = 'LAUREA_TRIENNALE'
    LAUREA_MAGISTRALE = 'LAUREA_MAGISTRALE'
    LAUREA_MAGISTRALE_CICLO_UNICO = 'LAUREA_MAGISTRALE_CICLO_UNICO'
    MASTER_I_LIVELLO = 'MASTER_I_LIVELLO'
    MASTER_II_LIVELLO = 'MASTER_II_LIVELLO'
    DOTTORATO = 'DOTTORATO'
    LAUREA_VECCHIO_ORDINAMENTO = 'LAUREA_VECCHIO_ORDINAMENTO'
    ALTRO_TITOLO_UNIVERSITARIO = 'ALTRO_TITOLO_UNIVERSITARIO'
    UNKNOWN = 'UNKNOWN'


class Status(str, Enum):
    COMPLETED = 'COMPLETED'
    ONGOING = 'ONGOING'
    INCOMPLETE = 'INCOMPLETE'
    UNKNOWN = 'UNKNOWN'


class InstitutionResolution(str, Enum):
    EXPLICIT = 'explicit'
    RESOLVED = 'resolved'
    AMBIGUOUS = 'ambiguous'


class Qualification(BaseModel):
    model_config = ConfigDict(extra='forbid')
    university: Optional[str]
    # Nullable defaults preserve readability of old CSV state files.
    institution_raw: Optional[str] = None
    study_city: Optional[str] = None
    institution_resolution: Optional[InstitutionResolution] = None
    institution_evidence: Optional[str] = None
    degree_type: Optional[DegreeType]
    field_of_study: Optional[str]
    graduation_year: Optional[int]
    # Default keeps previously saved results readable without inventing a grade.
    graduation_grade: Optional[str] = None
    grade_evidence: Optional[str] = None
    status: Status
    evidence: str


class EducationResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    education: list[Qualification]
