"""Schemas for the intermediate occurrences and final education databases.

The Italian field names are part of the JSON format and must remain stable.
"""

from pydantic import BaseModel


class Occorrenza(BaseModel):
    parola: str = ''
    testo: str = ''


class UtenteOccorrenze(BaseModel):
    nome: str = ''
    occorrenze: list[Occorrenza]


class BodyUtenti(BaseModel):
    utenti: list[UtenteOccorrenze]


class Universita(BaseModel):
    nome: str = ''
    corso: str = ''
    voto: str = ''


class UtenteUniversita(BaseModel):
    nome: str = ''
    universita: list[Universita]


class BodyUtenteUniversita(BaseModel):
    utenti: list[UtenteUniversita]
