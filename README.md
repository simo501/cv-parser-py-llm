# CV education extractor

Estrae dai CV italiani e inglesi università, corsi di studio, licei e diplomi con OpenAI e produce un CSV. Include una pipeline alternativa con Ollama. I risultati dipendono dalla qualità del testo e del modello e richiedono verifica.

## Installazione

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p raw_data/assets raw_data/output
```

Serve Python 3.9+. Per i PDF serve `pdftotext`; per le scansioni servono anche OCRmyPDF e Tesseract con il modello italiano `ita`. Controlla le lingue con `tesseract --list-langs`; su macOS/Homebrew puoi installarle con `brew install tesseract-lang`. Ollama serve solo per la pipeline locale alternativa.

Esegui tutti i comandi dalla cartella principale del repository.

## Utilizzo con OpenAI

```sh
export OPENAI_API_KEY="la-tua-chiave"
export OPENAI_MODEL="gpt-4o-mini"

# Legge i file .txt direttamente nella cartella, senza includere le sottocartelle
python extract_education.py --input-dir "raw_data/ready text" --output raw_data/output/education.csv
```

Per partire dai PDF, usa `--input-dir raw_data/cv`: lo script applica OCR e conversione in una cartella temporanea. Aggiungi `--no-ocr` per PDF digitali già leggibili. `--model NOME` prevale su `OPENAI_MODEL`; il modello deve supportare Structured Outputs. Il valore predefinito è `gpt-4o-mini`.

**A OpenAI viene inviato il testo completo del CV**, senza il filtro per parole chiave. I `.txt` vengono letti come UTF-8, con ripiego Latin-1. Le richieste impostano `store=False`, che non equivale a una garanzia di conservazione zero. Usa il servizio secondo le autorizzazioni e le politiche di trattamento applicabili ai tuoi documenti.

Il CSV UTF-8 contiene queste colonne:

```text
filename,university,degree_type,field_of_study,graduation_year,graduation_grade,status,evidence
```

- Una riga per percorso formativo; `university` contiene anche il nome della scuola superiore.
- Un CV analizzato senza percorsi identificati produce una riga con il solo `filename`.
- Un CV fallito produce una riga con `status=FAILED`; il terminale ne mostra il nome.
- Gli altri stati sono `COMPLETED`, `ONGOING`, `INCOMPLETE`, `UNKNOWN`.
- Le categorie sono `LICEO`, `DIPLOMA_SCUOLA_SUPERIORE`, `LAUREA_INDEFINITO`, `LAUREA_TRIENNALE`, `LAUREA_MAGISTRALE`, `LAUREA_MAGISTRALE_CICLO_UNICO`, `MASTER`, `MASTER_I_LIVELLO`, `MASTER_II_LIVELLO`, `DOTTORATO`, `LAUREA_VECCHIO_ORDINAMENTO`, `ALTRO_TITOLO_UNIVERSITARIO`, `UNKNOWN`; i dati mancanti restano vuoti nel CSV.
- `LAUREA_INDEFINITO` indica una laurea di livello non specificato; `MASTER` un master di tipo non specificato. Non vengono presunti livello o completamento dai soli anni.
- `evidence` deve contenere testo, ma non viene confrontata automaticamente con il CV: controlla le affermazioni del modello.
- `graduation_grade` contiene il voto finale universitario nella forma originale, inclusi denominatore e lode se indicati (es. `110 e lode/110`). Resta vuoto se manca o non è associabile con certezza al titolo; non contiene voti di singoli esami o della scuola superiore. I risultati precedenti restano leggibili con voto vuoto: per estrarlo nuovamente usa un nuovo output, con nuove richieste API.

Lo script salva incrementalmente un file `<output>.state.json`. Rilancia **lo stesso comando** per saltare i file completati e riprovare quelli falliti. Il controllo usa SHA-256 del file, modello, impostazione OCR e versione della pipeline. Cambiare soltanto il prompt non forza una nuova analisi: per confrontarlo usa un nuovo output, con nuove richieste e costi.

Ogni output deve essere dedicato a una sola cartella; non eseguire due processi sullo stesso output. Se rimuovi file dalla cartella di input, alla successiva esecuzione le relative righe vengono rimosse dal CSV. Non cancellare lo stato se vuoi riprendere il lavoro. Il comando termina con errore se almeno un CV fallisce. L'elaborazione è sequenziale; non c'è ancora parallelismo nelle richieste API.

## Contare i token dei PDF prima dell’estrazione

Il comando dedicato usa l’endpoint OpenAI di conteggio, senza generare risposte:

```sh
# Prima prova: primi 10 PDF, ordinati per nome
python -m cv_parser.tools.count_pdf_tokens --limit 10

# Tutti i PDF in raw_data/cv/
python -m cv_parser.tools.count_pdf_tokens
```

Serve `OPENAI_API_KEY`. Il modello predefinito è `gpt-6.1-sol`; puoi cambiarlo con `--model`. Il comando invia direttamente ogni PDF, il prompt corrente e lo schema JSON dell’estrazione, senza fare OCR locale. Il dettaglio delle pagine è `high`; per confrontare `--detail low` scegli anche un altro `--output`.

Il report `raw_data/output/pdf_tokens.json` contiene i conteggi individuali, il totale dei file selezionati e gli errori. Viene salvato dopo ogni file: ripetendo il comando riusa i conteggi dei PDF invariati e riprova quelli falliti. Il report è legato a cartella, modello, dettaglio, prompt e schema; se li cambi, scegli un nuovo output. `--input-dir` e `--output` consentono percorsi personalizzati. Il totale include solo file contati con successo: non è il totale dell’intera cartella se usi `--limit` o alcuni file falliscono.

Il [conteggio dell’input è gratuito](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens), ma richiede l’invio dei PDF al servizio. Non prevede il costo dei token di output e ragionamento della futura estrazione. L’estrazione attuale continua a inviare il testo: questo strumento conta la richiesta PDF diretta che potremmo usare per la nuova modalità, senza implementarla né avviarla.

## Download, OCR e conversione

```sh
# Scarica i PDF elencati in raw_data/assets/cv_links.txt dentro raw_data/cv/
python -m cv_parser.tools.download_cvs

# OCR: raw_data/cv/ → raw_data/ocr pdfs/, 4 PDF simultanei e 2 processi per PDF
./scripts/ocr_all_pdfs.sh raw_data/cv "raw_data/ocr pdfs" 4 2

# PDF → testo UTF-8: raw_data/ocr pdfs/ → raw_data/ready text/
python -m cv_parser.pdf_text
```

Il download salta i file già presenti e segnala gli errori in `raw_data/cv/download-errors.txt`. Puoi scegliere percorsi diversi con `--links` e `--output-folder`.

L'OCR corregge rotazione e inclinazione e salta le pagine con testo già presente: ciò può lasciare incompleta una pagina mista con testo e immagini. La conversione usa `-i`, `-o` e `-j` per scegliere input, output e parallelismo; rifiuta output già esistenti o nomi in conflitto.

Per un singolo PDF problematico puoi confrontare l'originale con una versione a OCR forzato:

```sh
mkdir -p "raw_data/ocr broken forced" "raw_data/text broken"
ocrmypdf -l ita --force-ocr "raw_data/ocr broken/NOME.pdf" "raw_data/ocr broken forced/NOME.pdf"
pdftotext -enc UTF-8 "raw_data/ocr broken forced/NOME.pdf" "raw_data/text broken/NOME.txt"
```

Un testo selezionabile può comunque essere estratto male; controlla l'output prima di sostituire i testi esistenti. L'OCR forzato non garantisce il recupero del documento.

## Duplicati

```sh
# Elenca i file identici byte per byte; aggiungi --delete per cancellare le copie
python -m cv_parser.tools.remove_duplicates "raw_data/ready text"

# Elenca i PDF duplicati ignorando metadati; aggiungi --delete per eliminare le copie
python -m cv_parser.tools.remove_duplicate_pdfs raw_data/cv

# Consolida le righe CSV associate a copie identiche dei PDF
python -m cv_parser.tools.merge_duplicate_cvs \
  --input raw_data/output/education.csv --pdf-dir raw_data/cv --output raw_data/output/education_merged.csv
```

SHA-256 del file rileva copie identiche, ma due PDF con lo stesso testo possono avere hash diversi per metadati o struttura. Confrontare il testo estratto ignora queste differenze, ma non prova che immagini, firme e contenuti visivi siano identici. I PDF senza testo estraibile non devono essere raggruppati soltanto perché producono tutti una stringa vuota.

`remove_duplicate_pdfs` usa `pypdf` per riscrivere ogni PDF in memoria senza dizionario Info, metadati XMP (anche di pagine e risorse) e ID del documento, poi calcola SHA-256. Conserva il primo file in ordine alfabetico e, con `--delete`, elimina le copie; non modifica gli originali conservati. Analizza solo la cartella indicata, ignora link simbolici e file non PDF e salta i PDF cifrati o illeggibili segnalando un errore. Confronta il documento completo, comprese immagini e annotazioni: differenze di struttura o compressione possono comunque impedire il riconoscimento di PDF visivamente uguali.

Il consolidamento CSV raggruppa solo nomi di persona uguali, ricavati dal filename, con PDF identici per SHA-256. Conserva righe diverse e la massima molteplicità di ciascuna riga; aggiunge `persona`, `pdf_diversi` e `source_files`. `pdf_diversi=SI` può indicare versioni diverse o omonimi. File mancanti o non riconosciuti restano separati. Non sovrascrive il CSV originale o un output esistente e non corregge le classificazioni.

## Pipeline Ollama alternativa

```sh
ollama pull qwen3:8b
python -m cv_parser.legacy.create_model
python -m cv_parser.legacy.contexts -i "raw_data/ready text" -ojson raw_data/output/occurrences.json
python -m cv_parser.legacy.ollama_parser -i raw_data/output/occurrences.json -ojson raw_data/output/education.json
```

Richiede il server Ollama attivo. Il filtro conserva le sezioni di formazione riconosciute, altrimenti finestre unite attorno alle parole chiave, infine il testo completo come ripiego. Il modello locale restituisce un solo corso per risposta e può perdere titoli multipli. I checkpoint consentono la ripresa con input e modello invariati.

## Struttura dei sorgenti

Il comando principale è `extract_education.py`; il codice importabile è raccolto in `cv_parser/`, con nomi Python uniformi. Le utility si avviano con `python -m`, non direttamente dal loro percorso.

| Percorso | Funzione |
| --- | --- |
| `extract_education.py` | Avvia la pipeline OpenAI; mantiene il comando principale esistente. |
| `cv_parser/batch.py` | Gestisce batch, fingerprint, stato incrementale, errori e CSV. |
| `cv_parser/openai.py` | Contiene il prompt, la chiamata API e la validazione della risposta. |
| `cv_parser/models.py` | Definisce lo schema Pydantic e le categorie formative. |
| `cv_parser/documents.py` | Legge testi o applica OCR e conversione ai PDF. |
| `cv_parser/pdf_text.py` | Converte i PDF con pdftotext, anche come comando batch. |
| `cv_parser/tools/count_pdf_tokens.py` | Conta i token di PDF, prompt e schema con report incrementale. |
| `cv_parser/tools/download_cvs.py` | Scarica i CV dai link e registra i fallimenti. |
| `cv_parser/tools/extract_links.py` | Estrae i link HTML con titolo `Curriculum vitae` (`-i` e `-o`). |
| `cv_parser/tools/remove_duplicates.py` | Trova o elimina copie identiche per SHA-256. |
| `cv_parser/tools/remove_duplicate_pdfs.py` | Trova o elimina PDF duplicati per SHA-256 senza metadati. |
| `cv_parser/tools/merge_duplicate_cvs.py` | Consolida il CSV delle copie identiche dei CV. |
| `cv_parser/legacy/contexts.py` | Seleziona i passaggi per la pipeline Ollama. |
| `cv_parser/legacy/create_model.py` | Crea il modello Ollama personalizzato. |
| `cv_parser/legacy/ollama_parser.py` | Analizza i passaggi con Ollama e salva il JSON. |
| `cv_parser/legacy/models.py` | Schemi JSON della pipeline Ollama. |
| `scripts/ocr_all_pdfs.sh` | OCR parallelo dei PDF. |
| `tests/` | Test della pipeline e della generazione CSV. |
| `raw_data/assets/` | Link raccolti e dataset universitari di riferimento, non usati dal modello. |
| `requirements.txt` | Dipendenze Python. |
| `.gitignore` | Esclusioni di dati locali, segreti, ambienti e cache. |
| `LICENSE` | GNU GPLv3.0. |

Le vecchie utility nella cartella principale sono state spostate nei moduli indicati nella tabella: aggiorna eventuali comandi personali.

## Dati locali e verifiche

Tutti i dati locali sono raccolti in `raw_data/`, interamente esclusa da Git:

```text
raw_data/
├── assets/              # link ai CV e dataset universitari di riferimento
├── cv/                  # PDF originali scaricati
├── ocr pdfs/            # PDF dopo OCR
├── ready text/          # testi da inviare al modello
├── output/              # CSV, stato incrementale e report dei duplicati
├── ocr broken/          # PDF OCR problematici
├── ocr broken forced/   # tentativi di recupero con OCR forzato
└── text broken/         # testi dei tentativi di recupero
```

Il codice usa questi percorsi predefiniti. Le cartelle preesistenti sono state spostate senza modificare i file. Lo stato accanto ai CSV rimane utilizzabile: riprendi con lo stesso modello e il nuovo percorso del CSV. I report storici possono riportare i vecchi percorsi.

I link e i dataset sotto `raw_data/assets/` sono dati locali e non vengono distribuiti con un nuovo clone. Fornisci `raw_data/assets/cv_links.txt` prima di eseguire il download, oppure estrailo da un HTML:

```sh
python -m cv_parser.tools.extract_links -i pagina.html -o raw_data/assets/cv_links.txt
```

Anche `.venv/`, `.env` e i file di stato sono ignorati. Mantieni gli output personalizzati dentro `raw_data/` per escluderli da Git; non pubblicare chiavi o CV. I dati già pubblicati restano nella cronologia Git: spostarli in una cartella ignorata non cancella la cronologia.

```sh
python -m unittest discover -s tests -v
```

I test usano risposte API simulate: verificano il codice e i formati, non la precisione del modello sui CV reali.
