# CV education extractor

Estrae dai CV i passaggi relativi alla formazione e usa un modello Ollama locale per individuare università, corsi di laurea e voti. È pensato soprattutto per CV in italiano. OCR e LLM possono commettere errori: verifica sempre i risultati.

## Installazione

Servono Python 3.9+, `pdftotext`, [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) e Tesseract con il modello italiano (`ita`) per i PDF acquisiti come immagini, e [Ollama](https://ollama.com/) per l'estrazione con LLM. Verifica le lingue disponibili con `tesseract --list-langs`; su macOS con Homebrew puoi installarle con `brew install tesseract-lang`.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen3:8b
python ollama-custom-model.py
```

Avvia il server Ollama se non è già attivo. Il comando crea o aggiorna il modello locale `universities-finder`; `--base-model` e `--name` consentono di cambiarne base e nome.

## Scaricare i CV

Per scaricare i PDF elencati in `assets/cv_links.txt` nella cartella `cv/`, esclusa da Git:

```sh
python download-cvs.py
```

Il comando salta i file già scaricati e registra gli errori in `cv/download-errors.txt`. Ripetilo per riprovare i download falliti. URL diversi con lo stesso nome vengono segnalati senza sovrascrivere i file. Usa `--links` e `--output-folder` per scegliere percorsi diversi.

## Utilizzo

```sh
# Facoltativo: OCR delle pagine senza testo, in italiano
./ocr_all_pdfs.sh cv "ocr pdfs" 4 2

# Converte i PDF in testo
python translate-pdf-2-text.py

# Cerca parole chiave e salva i passaggi
python database-generator.py -i "ready text" -ojson occurrences.json

# Estrae università, corso e voto
python ollama-data-parser.py -i occurrences.json -ojson education.json
```

Le cartelle predefinite dell'OCR sono `cv/` in ingresso e `ocr pdfs/` in uscita: puoi quindi eseguire anche solo `./ocr_all_pdfs.sh`. I due numeri configurano rispettivamente i PDF elaborati in parallelo e i processi OCR per PDF; se omessi valgono 4 e 2. Lo script segnala i file che falliscono e termina con errore se almeno uno non è stato elaborato. La conversione usa per impostazione predefinita `ocr pdfs/` in ingresso e `ready text/` in uscita; puoi cambiarle con `-i` e `-o` e impostare i processi con `-j`.

Lo script OCR corregge rotazione e inclinazione e salta le pagine che contengono già testo. Una pagina con testo e immagini contenenti altro testo può quindi richiedere una verifica manuale. Se i PDF contengono già testo selezionabile, usa direttamente la loro cartella nel secondo comando. Il nome di ciascun file di testo diventa l'etichetta della persona. Il filtro cerca sezioni di formazione con titoli riconosciuti; se non le trova, usa finestre di testo attorno a parole chiave e unisce quelle sovrapposte. Se non trova neppure parole chiave, conserva il CV completo. Il database intermedio indica la scelta con `sezione`, `contesto` o `testo_completo`; tutti i passaggi sono inviati al modello. Il riconoscimento dei titoli è euristico: verifica che non escluda informazioni utili. Il modello attuale richiede una sola università e un solo corso per risposta e può quindi omettere titoli multipli nello stesso passaggio. Le risposte prive di università o corso sono segnalate e scartate. Per usare un altro modello compatibile, passa `--model NOME` all'ultimo comando.

L’analisi Ollama salva un checkpoint dopo ogni persona: riesegui lo stesso comando per riprenderla dopo un errore. Il checkpoint è legato al contenuto del file e al nome del modello. Il risultato finale non sovrascrive un file già esistente; scegli un altro percorso. La conversione PDF rifiuta nomi di output duplicati o già esistenti. I CV e gli output possono contenere dati personali.

## File

| File o cartella | Funzione |
| --- | --- |
| `download-cvs.py` | Scarica i CV dai link, con ripresa e rapporto degli errori. |
| `ocr_all_pdfs.sh` | Applica OCR ai PDF di una cartella. |
| `translate-pdf-2-text.py` | Converte i PDF in file di testo con `pdftotext`. |
| `database-generator.py` | Seleziona sezioni o contesti di formazione e crea il JSON intermedio. |
| `ollama-custom-model.py` | Crea o aggiorna il modello Ollama con le istruzioni di estrazione. |
| `ollama-data-parser.py` | Analizza i contesti con Ollama e salva i dati universitari. |
| `models_database.py` | Definisce gli schemi Pydantic dei due database JSON. |
| `html-link-extractor.py` | Estrae da un HTML i link con titolo `Curriculum vitae`: `python html-link-extractor.py -i page.html -o links.txt`. |
| `remove-duplicates.py` | Trova file identici: `python remove-duplicates.py CARTELLA`. Aggiungi `--delete` per cancellare i duplicati. |
| `requirements.txt` | Elenca le dipendenze Python. |
| `tests/` | Contiene i test della pipeline, eseguibili con `python -m unittest discover -s tests`. |
| `db.json` | Database di occorrenze già presente nel progetto. |
| `assets/cv_links.txt` | Elenco di link ai CV già raccolti. |
| `assets/universities/` | Dataset completo e filtrato delle università, conservati come dati di riferimento; la pipeline non li usa. |
| `.gitignore` | Esclude ambienti, cache e cartelle di lavoro locali da Git. |
| `LICENSE` | Licenza GNU GPLv3.0. |
