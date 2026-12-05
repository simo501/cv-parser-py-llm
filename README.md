# CV education extractor

Estrae dai CV la formazione universitaria e, con OpenAI, anche la scuola superiore. È pensato soprattutto per CV in italiano. OCR e LLM possono commettere errori: verifica sempre i risultati.

## Installazione

Servono Python 3.9+, `pdftotext`, [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) e Tesseract con il modello italiano (`ita`) per i PDF acquisiti come immagini, e [Ollama](https://ollama.com/) per l'estrazione con LLM. Verifica le lingue disponibili con `tesseract --list-langs`; su macOS con Homebrew puoi installarle con `brew install tesseract-lang`.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Per la sola pipeline locale Ollama, avvia il server ed esegui `ollama pull qwen3:8b` e `python ollama-custom-model.py`. Quest’ultimo crea o aggiorna `universities-finder`; `--base-model` e `--name` consentono di cambiarne base e nome.

## Pipeline OpenAI: PDF o testo → CSV

Installa le dipendenze, imposta la chiave nell’ambiente senza inserirla nel codice e avvia l’estrazione:

```sh
pip install -r requirements.txt
export OPENAI_API_KEY="la-tua-chiave"
export OPENAI_MODEL="gpt-4o-mini"  # facoltativo: serve un modello con Structured Outputs
python extract_education.py --input-dir cv --output output/education.csv
```

La cartella di input viene letta al primo livello e può contenere PDF e file `.txt` UTF-8 o Latin-1 (usato come ripiego se non sono UTF-8). Le nuove conversioni PDF producono testo UTF-8. Per i PDF lo script usa OCRmyPDF/Tesseract e `pdftotext` come la pipeline esistente, con OCR italiano e pagine già testuali preservate. Se i PDF sono già digitali, aggiungi `--no-ocr` per usare direttamente `pdftotext`. `--model` sovrascrive `OPENAI_MODEL`. Le richieste inviano il **testo completo del CV** a OpenAI e impostano `store=False`: valuta autorizzazioni, costi e politiche di conservazione applicabili prima di eseguirle. Il testo completo aiuta a non perdere qualifiche, ma i CV molto lunghi possono superare il contesto del modello.

Il CSV UTF-8 contiene una riga per ciascun percorso universitario o di scuola superiore, oppure una riga vuota per un CV senza percorsi identificati. La colonna `university` contiene il nome dell’istituzione, anche quando si tratta di una scuola. `degree_type` può essere `LICEO`, `DIPLOMA_SCUOLA_SUPERIORE`, `LAUREA_INDEFINITO` (laurea citata senza livello specificato), `LAUREA_TRIENNALE`, `LAUREA_MAGISTRALE`, `LAUREA_MAGISTRALE_CICLO_UNICO`, `MASTER` (master di tipo non specificato), `MASTER_I_LIVELLO`, `MASTER_II_LIVELLO`, `DOTTORATO`, `LAUREA_VECCHIO_ORDINAMENTO`, `ALTRO_TITOLO_UNIVERSITARIO`, `UNKNOWN` o vuoto se non noto. Status: `COMPLETED`, `ONGOING`, `INCOMPLETE`, `UNKNOWN`. Il modello interpreta queste categorie: verifica sempre le evidenze e i risultati, in particolare titoli multipli e stati di completamento. Il campo `evidence` deve contenere testo, ma non viene verificato automaticamente che sia presente nel CV originale.

Accanto al CSV viene salvato `<nome>.csv.state.json`, contenente hash, configurazione e risultati. Ogni risultato viene salvato subito; rilancia lo stesso comando per saltare i file già completati e riprovare quelli falliti. File modificati o un modello diverso vengono rielaborati; risultati di file rimossi dall’input vengono rimossi dal CSV. Usa un CSV distinto per ogni cartella di input e non avviare due processi sullo stesso output contemporaneamente. I file falliti hanno una riga con `status` uguale a `FAILED` (errore di elaborazione, non stato del titolo); vengono riprovati al prossimo avvio. Il comando termina con codice diverso da zero se ci sono errori. Non cancellare lo stato se vuoi riprendere il lavoro. I CV completati prima dell’aggiunta dei licei non vengono rielaborati automaticamente: per includerli usa un nuovo file CSV; questo comporta nuove richieste API e costi.

La cartella predefinita `output/` e i file di stato sono ignorati da Git; un percorso CSV personalizzato potrebbe non esserlo. CSV e stato contengono dati personali: proteggili e cancellali secondo le tue necessità. `store=False` non elimina automaticamente gli altri eventuali obblighi o tempi di conservazione del servizio.

## Consolidare copie dello stesso CV

```sh
python3 merge_duplicate_cvs.py --input output/cv_con_licei_master.csv --pdf-dir cv --output output/cv_con_licei_master_senza_duplicati.csv
```

Lo script crea un nuovo CSV senza sovrascrivere quello originale o un output esistente. La colonna `persona` è ricavata dal nome del file, sostituendo gli underscore con spazi; se il formato non è riconosciuto resta vuota. La grafia è quella del nome file e potrebbe non conservare apostrofi o maiuscole originali. `pdf_diversi` vale `SI` quando lo stesso nome è associato a PDF con hash diversi: possono essere versioni diverse, file identici nel testo ma differenti nei metadati, o omonimi. Riconosce come copie soltanto i file con lo stesso nome di persona nel nome file e PDF identici per SHA-256. Unisce le righe identiche tra queste copie, conserva tutte le righe diverse e riporta i file di provenienza nella colonna `source_files`; `filename` indica il primo file della riga. Mantiene il massimo numero di occorrenze della stessa riga in un singolo file, perché possono rappresentare titoli distinti. PDF diversi, mancanti o con nomi non riconosciuti restano separati. Lo script non corregge errori del modello né identifica qualifiche equivalenti espresse con parole diverse.

## Scaricare i CV

Per scaricare i PDF elencati in `assets/cv_links.txt` nella cartella `cv/`, esclusa da Git:

```sh
python download-cvs.py
```

Il comando salta i file già scaricati e registra gli errori in `cv/download-errors.txt`. Ripetilo per riprovare i download falliti. URL diversi con lo stesso nome vengono segnalati senza sovrascrivere i file. Usa `--links` e `--output-folder` per scegliere percorsi diversi.

## Pipeline Ollama esistente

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
| `extract_education.py` | Gestisce batch OpenAI, ripresa e CSV. |
| `merge_duplicate_cvs.py` | Consolida le righe identiche provenienti da copie identiche dei CV. |
| `document_text.py` | Riusa OCRmyPDF e la conversione PDF→testo. |
| `openai_education.py` | Richiede e verifica l’estrazione strutturata. |
| `education_models.py` | Definisce lo schema e le categorie dei titoli. |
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
