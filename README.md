# CV education extractor

Estrae dai CV italiani e inglesi università, corsi di studio, licei e diplomi con OpenAI e produce un CSV. Include una pipeline alternativa con Ollama. I risultati dipendono dalla qualità del testo e del modello e richiedono verifica.

## Installazione

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p raw_data/assets raw_data/output/database
```

Serve Python 3.9+. Per i PDF serve `pdftotext`; per le scansioni servono anche OCRmyPDF e Tesseract con il modello italiano `ita`. Controlla le lingue con `tesseract --list-langs`; su macOS/Homebrew puoi installarle con `brew install tesseract-lang`. Ollama serve solo per la pipeline locale alternativa.

Esegui tutti i comandi dalla cartella principale del repository.

## Utilizzo con OpenAI

```sh
export OPENAI_API_KEY="la-tua-chiave"
export OPENAI_MODEL="gpt-6-luna"

# Legge i file .txt direttamente nella cartella, senza includere le sottocartelle
python extract_education.py --input-dir "raw_data/ready text" --output raw_data/output/database/education.csv
```

Per partire dai PDF, usa `--input-dir raw_data/cv`: lo script applica OCR e conversione in una cartella temporanea. Aggiungi `--no-ocr` per PDF digitali già leggibili. `--model NOME` prevale su `OPENAI_MODEL`; il modello deve supportare Structured Outputs. Il valore predefinito è `gpt-4o-mini`.

**A OpenAI viene inviato il testo completo del CV**, senza il filtro per parole chiave. I `.txt` vengono letti come UTF-8, con ripiego Latin-1. Le richieste impostano `store=False`, che non equivale a una garanzia di conservazione zero. Usa il servizio secondo le autorizzazioni e le politiche di trattamento applicabili ai tuoi documenti.

Il CSV UTF-8 contiene queste colonne:

```text
filename,university,institution_raw,study_city,institution_resolution,institution_evidence,degree_type,field_of_study,graduation_year,graduation_grade,grade_evidence,status,evidence
```

- Ogni percorso formativo occupa una riga. Se il CV nomina l’ateneo o la scuola, `institution_resolution` vale `explicit` e `university` riporta il nome scritto nel documento. Può trovarsi anche in un’altra sezione, purché il riferimento al titolo sia chiaro. `institution_raw` conserva la dicitura originale anche quando è indicata soltanto la facoltà o la sede degli studi.
- Per i riferimenti indiretti, `study_city` riporta il comune degli studi solo se è scritto in `evidence` o in `institution_evidence` ed è riferito a quel titolo. Il campo resta vuoto per le istituzioni esplicite. Una corrispondenza univoca nel catalogo MUR produce `resolved` e il nome dell’ateneo in `university`. Un riferimento indiretto irrisolto produce `ambiguous` con `university` vuoto. Se manca qualunque indicazione di istituzione o sede, questi campi rimangono vuoti.
- Un CV analizzato senza percorsi identificati produce una riga con il solo `filename`.
- Un CV fallito produce una riga con `status=FAILED`; il terminale ne mostra il nome.
- Gli altri stati sono `COMPLETED`, `ONGOING`, `INCOMPLETE`, `UNKNOWN`.
- Le categorie sono `LICEO`, `DIPLOMA_SCUOLA_SUPERIORE`, `LAUREA_INDEFINITO`, `LAUREA_TRIENNALE`, `LAUREA_MAGISTRALE`, `LAUREA_MAGISTRALE_CICLO_UNICO`, `MASTER`, `MASTER_I_LIVELLO`, `MASTER_II_LIVELLO`, `DOTTORATO`, `LAUREA_VECCHIO_ORDINAMENTO`, `ALTRO_TITOLO_UNIVERSITARIO`, `UNKNOWN`; i dati mancanti restano vuoti nel CSV.
- `LAUREA_INDEFINITO` indica una laurea di livello non specificato; `MASTER` un master di tipo non specificato. Non vengono presunti livello o completamento dai soli anni.
- `evidence` è un breve estratto che identifica il titolo. Anno di conseguimento e stato possono provenire da un altro passaggio chiaramente riferito allo stesso titolo. L’estratto include anno e stato solo se compaiono già nello stesso breve passaggio.
- `institution_evidence` documenta la dicitura dell’istituzione e `grade_evidence` documenta il voto. I tre estratti possono provenire da parti diverse del CV. Un’intestazione condivisa può sostenere più titoli, mentre ogni voto appartiene al proprio titolo. Python verifica esclusivamente il formato della risposta. Conserva citazioni, voti e titoli anche quando differiscono dal testo originale. L’attribuzione semantica al titolo richiede verifica sui casi dubbi.
- `graduation_grade` contiene il voto finale universitario nella forma originale, inclusi denominatore e lode se indicati (es. `110 e lode/110`). Resta vuoto se manca o non è associabile con certezza al titolo; non contiene voti di singoli esami o della scuola superiore. I risultati precedenti restano leggibili con voto vuoto: per estrarlo nuovamente usa un nuovo output, con nuove richieste API.

Lo script salva incrementalmente un file `<output>.state.json`. Rilancia **lo stesso comando** per saltare i file completati e riprovare quelli falliti. Il controllo usa SHA-256 del file, modello, impostazione OCR, versione della pipeline e impronta di prompt, schema, regole di risoluzione, catalogo MUR e modalità `pdftotext -layout`. Cambiare questi elementi invalida i risultati salvati e comporta nuove richieste API. Per mantenere intatti i CSV precedenti usa un nuovo output. I vecchi stati restano leggibili, con i nuovi campi di provenienza vuoti: ciò non li rende automaticamente validati secondo le nuove regole.

### Come viene identificato l’ateneo

Per un’istituzione nominata esplicitamente vale il testo del CV, qualunque sia il luogo o l’anno degli studi. Per una laurea con un riferimento indiretto, Python confronta il comune di svolgimento e la materia del titolo con l’offerta formativa nazionale del Ministero dell’Università e della Ricerca (MUR). Il comune si riferisce alla sede del corso, comprese le sedi distaccate. La residenza del candidato e la sede legale dell’ateneo sono informazioni diverse.

L’indice locale copre gli anni accademici dal 2001/02 al 2025/26. Con un anno di conseguimento dichiarato, il confronto considera le offerte disponibili nei due anni accademici che si sovrappongono a quell’anno solare. Per esempio, per una laurea del 2017 considera il 2016/17 e il 2017/18. Se l’anno manca, considera l’insieme degli atenei candidati nell’intero periodo coperto. Assegna `resolved` soltanto quando il corso e il comune individuano un unico ateneo identificato nel catalogo. Con più candidati, un anno fuori copertura o dati insufficienti, conserva la dicitura originale e assegna `ambiguous`. La ricerca copre le lauree triennali, magistrali, a ciclo unico e di livello non specificato. Master, dottorati, vecchio ordinamento e scuole restano identificabili tramite il loro nome nel CV.

L’indice compatto `cv_parser/data/degree_sites.csv.gz` è incluso nel repository e viene consultato senza connessione. Per rigenerarlo servono i tre CSV originali scaricabili dal MUR. [Anagrafica atenei](https://dati-ustat.mur.gov.it/dataset/metadati/resource/820aefe6-0662-4656-84ec-d8859a2a3b7e) · [Offerta formativa 2001–2009](https://dati-ustat.mur.gov.it/dataset/metadati/resource/289d519b-8887-42db-bb47-3410eea5764b) · [Offerta formativa 2010–2025](https://dati-ustat.mur.gov.it/dataset/metadati/resource/c0e63906-7190-4568-892b-0cf399f56071)

```sh
python scripts/build_institution_catalog.py \
  --atenei /percorso/atenei.csv \
  --courses-2001-2009 /percorso/offerta_2001_2009.csv \
  --courses-2010-2025 /percorso/offerta_2010_2025.csv
```

### Conversione e ripresa del batch

La conversione dei PDF ora usa `pdftotext -layout -enc UTF-8`, sia nel comando batch sia nell’estrazione PDF diretta. Non rigenera automaticamente i `.txt` già presenti; questi potrebbero provenire dalla vecchia conversione. Per il nuovo flusso genera una nuova cartella di testi con `-o`, così da non mescolare le due modalità.

Ogni output deve essere dedicato a una sola cartella; non eseguire due processi sullo stesso output. Se rimuovi file dalla cartella di input, alla successiva esecuzione le relative righe vengono rimosse dal CSV. Non cancellare lo stato se vuoi riprendere il lavoro. Il comando termina con errore se almeno un CV fallisce. L’elaborazione ordinaria è sequenziale. L’opzione `--batch` usa il servizio asincrono descritto sotto.

### Elaborazione con OpenAI Batch

Aggiungi `--batch` al comando di estrazione per usare la Batch API. Il modello predefinito per questa modalità è `gpt-6-luna`; `--model` e `OPENAI_MODEL` consentono di cambiarlo. Ogni richiesta invia il testo di un CV e lo schema Structured Outputs. Le risposte vengono validate rispetto allo schema JSON. La ricerca nel catalogo MUR arricchisce i riferimenti indiretti senza respingere il CV.

```sh
# Prepara localmente 50 documenti, senza richiedere la chiave API
python extract_education.py --batch --prepare-only --limit 50 \
  -i "raw_data/ready text" -o raw_data/output/database/education_batch_50.csv

# Invia il lavoro preparato e controlla una volta lo stato
python extract_education.py --batch --limit 50 \
  -i "raw_data/ready text" -o raw_data/output/database/education_batch_50.csv

# Riprendi lo stesso lavoro, attendi il completamento e importa il CSV
python extract_education.py --batch --wait --limit 50 \
  -i "raw_data/ready text" -o raw_data/output/database/education_batch_50.csv

# Dopo aver raccolto tutti i risultati, reinvia solo i CV falliti
python extract_education.py --batch --wait --retry-failed --limit 50 \
  -i "raw_data/ready text" -o raw_data/output/database/education_batch_50.csv
```

L’invio richiede `OPENAI_API_KEY`. Per tutto il corpus ometti `--limit` e scegli un nuovo output. `--limit` seleziona i primi N file in ordine di nome. Per usare un campione casuale, passa una cartella contenente i testi selezionati.

Il comando conserva richieste JSONL, copie esatte del testo inviato, ID remoti, risposte e stato nella cartella `<output>.batch/`. Mantieni cartella e CSV insieme e ripeti il comando con gli stessi argomenti. Il testo salvato conserva il contenuto inviato al servizio. Cambiare prompt, schema, catalogo, modello, limite o cartella richiede un nuovo output. Questi artefatti contengono dati dei CV e vanno conservati sotto `raw_data/`.

Le richieste vengono suddivise in lavori da massimo 50.000 righe e 190 MB. Il tempo di completamento previsto dalla Batch API arriva a 24 ore. `--wait` controlla ogni 60 secondi; interrompere il comando lascia il lavoro remoto attivo e permette di riprenderlo. Senza `--wait`, il comando restituisce lo stato disponibile e importa gli eventuali risultati già conclusi. Durante l’attesa il CSV contiene solo i risultati raccolti e i fallimenti conosciuti.

Anche i lavori scaduti o cancellati vengono raccolti per conservare i risultati parziali. I CV con errori API, risposte mancanti o formato non valido ricevono `status=FAILED`; `--retry-failed` crea nuove richieste soltanto per questi documenti e può comportare nuovi costi. Gli errori locali di lettura o conversione richiedono la correzione della sorgente e una nuova preparazione. Una disconnessione durante l’invio attiva il recupero del lavoro tramite il suo identificativo locale nei metadati remoti. Se il recupero resta incerto, il comando si ferma e richiede di verificare i lavori nel progetto OpenAI prima di un nuovo invio.

Le citazioni e i voti restano quelli restituiti dal modello, inclusi eventuali voti scolastici. Nessun controllo di corrispondenza con il testo può escludere un titolo o un CV. Per i riferimenti indiretti Python usa città, materia e anno estratti dal modello per cercare un ateneo nel catalogo MUR. Se la ricerca non produce un unico candidato o il catalogo non è leggibile, il riferimento resta ambiguo e l’estrazione viene conservata. Le istituzioni esplicite restano come restituite dal modello.

Per riapplicare schema e ricerca MUR alle risposte già scaricate senza nuove richieste API:

```sh
python extract_education.py --batch --reimport -o raw_data/output/database/education_gpt6_luna_batch_50.csv
```

Questa modalità usa un CSV dedicato con stato Batch separato. La modalità sequenziale continua a usare il proprio file `.state.json`. [Guida ufficiale Batch API](https://developers.openai.com/api/docs/guides/batch)

## Contare i token dei PDF prima dell’estrazione

Il comando dedicato usa l’endpoint OpenAI di conteggio, senza generare risposte:

```sh
# Prima prova: primi 10 PDF, ordinati per nome
python -m cv_parser.tools.count_pdf_tokens --limit 10

# Tutti i PDF in raw_data/cv/
python -m cv_parser.tools.count_pdf_tokens
```

Serve `OPENAI_API_KEY`. Il modello predefinito è `gpt-6.1-sol`; puoi cambiarlo con `--model`. Il comando invia direttamente ogni PDF, il prompt corrente e lo schema JSON dell’estrazione, senza fare OCR locale. Il dettaglio delle pagine è `high`; per confrontare `--detail low` scegli anche un altro `--output`.

Il report `raw_data/output/reports/tokens/pdf_tokens.json` contiene i conteggi individuali, il totale dei file selezionati e gli errori. Viene salvato dopo ogni file: ripetendo il comando riusa i conteggi dei PDF invariati e riprova quelli falliti. Il report è legato a cartella, modello, dettaglio, prompt e schema; se li cambi, scegli un nuovo output. `--input-dir` e `--output` consentono percorsi personalizzati. Il totale include solo file contati con successo: non è il totale dell’intera cartella se usi `--limit` o alcuni file falliscono.

Il [conteggio dell’input è gratuito](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens), ma richiede l’invio dei PDF al servizio. Non prevede il costo dei token di output e ragionamento della futura estrazione. L’estrazione attuale continua a inviare il testo: questo strumento conta la richiesta PDF diretta che potremmo usare per la nuova modalità, senza implementarla né avviarla.

## Download, OCR e conversione

```sh
# Raccoglie i link CV da tutte e sei le sezioni delle politiche 2022
python -m cv_parser.tools.extract_links

# Scarica i PDF elencati in raw_data/assets/cv_links.txt dentro raw_data/cv/
python -m cv_parser.tools.download_cvs

# OCR incrementale, 4 PDF simultanei e 2 processi per PDF; riprova i falliti con --force-ocr
./scripts/ocr_all_pdfs.sh

# PDF → testo UTF-8: raw_data/ocr/ready_for_pdf2text/ → raw_data/ready text/
python -m cv_parser.pdf_text
```

Il download salta i file già presenti e segnala gli errori in `raw_data/cv/download-errors.txt`. Puoi scegliere percorsi diversi con `--links` e `--output-folder`.

L'estrattore legge i sei dataset JSON pubblici usati dalla [pagina DAIT delle politiche 2022](https://dait.interno.gov.it/elezioni/trasparenza/elezioni-politiche-2022): Camera Italia plurinominale, Camera Italia uninominale, Camera Estero, Senato Italia plurinominale, Senato Italia uninominale e Senato Estero. Include tutti i candidati dei dataset, indipendentemente dalla paginazione delle tabelle, e soltanto i documenti di tipo CV. Stampa i conteggi per sezione, elimina URL ripetuti e salva URL assoluti in `raw_data/assets/cv_links.txt` (personalizzabile con `-o`). Non scarica i PDF. Se una sezione fallisce, termina con errore senza sostituire l'output precedente. I percorsi sono specifici delle elezioni 2022; i link estratti non vengono verificati scaricando ogni documento.

Su macOS, se Python segnala `CERTIFICATE_VERIFY_FAILED` perché non trova le autorità di certificazione, puoi usare il bundle di sistema: `SSL_CERT_FILE=/etc/ssl/cert.pem python -m cv_parser.tools.extract_links`. La verifica HTTPS rimane attiva.

L'OCR riusa i PDF già elaborati solo dopo aver verificato che `pdftotext` li legga e trovi almeno 40 caratteri alfanumerici utili, escludendo semplici filigrane di scansione. Corregge rotazione e inclinazione e usa `--skip-text` nel primo tentativo; i fallimenti vengono riprovati con `--force-ocr`. Gli output forzati riusciti sono disponibili anche in `ready_for_pdf2text/`, tramite hard link quando possibile. Gli originali restano intatti. Un controllo automatico del testo non garantisce qualità, completezza o ordine di lettura: le pagine senza testo e i recuperi parziali restano segnalati nello stato.

`raw_data/output/reports/ocr/state.json` registra SHA-256 dell'originale, provenienza, tentativi e risultati per ogni PDF; le liste `failed_standard.txt`, `forced_success.txt` e `failed_after_force.txt` distinguono i casi. I log completi sono in `raw_data/output/logs/ocr/standard/` e `forced/`. Per i quattro recuperi con contenuto di `raw_data/recovery/partial/`, `raw_data/recovery/ocr_sources/` contiene copie con catalogo PDF ricostruito e verificato: sono le sorgenti usate dall’OCR, con un avviso esplicito di possibile incompletezza. Le versioni sperimentali vuote sotto `recovery/repaired/` non vengono usate. I file falliti non entrano nella cartella pronta.

La conversione successiva usa `-i`, `-o` e `-j` per scegliere input, output e parallelismo; rifiuta output già esistenti o nomi in conflitto. L'OCR da solo non rigenera i testi preesistenti.

Per un singolo PDF problematico puoi confrontare l'originale con una versione a OCR forzato:

```sh
mkdir -p raw_data/ocr/forced_success raw_data/text_review
ocrmypdf -l ita --force-ocr raw_data/cv/NOME.pdf raw_data/ocr/forced_success/NOME.pdf
pdftotext -enc UTF-8 raw_data/ocr/forced_success/NOME.pdf raw_data/text_review/NOME.txt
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
  --input raw_data/output/database/education.csv --pdf-dir raw_data/cv --output raw_data/output/database/education_merged.csv
```

SHA-256 del file rileva copie identiche, ma due PDF con lo stesso testo possono avere hash diversi per metadati o struttura. Confrontare il testo estratto ignora queste differenze, ma non prova che immagini, firme e contenuti visivi siano identici. I PDF senza testo estraibile non devono essere raggruppati soltanto perché producono tutti una stringa vuota.

`remove_duplicate_pdfs` usa `pypdf` per riscrivere ogni PDF in memoria senza dizionario Info, metadati XMP (anche di pagine e risorse) e ID del documento, poi calcola SHA-256. Conserva il primo file in ordine alfabetico e, con `--delete`, elimina le copie; non modifica gli originali conservati. Analizza solo la cartella indicata, ignora link simbolici e file non PDF e salta i PDF cifrati o illeggibili segnalando un errore. Confronta il documento completo, comprese immagini e annotazioni: differenze di struttura o compressione possono comunque impedire il riconoscimento di PDF visivamente uguali.

Il consolidamento CSV raggruppa solo nomi di persona uguali, ricavati dal filename, con PDF identici per SHA-256. Conserva righe diverse e la massima molteplicità di ciascuna riga; aggiunge `persona`, `pdf_diversi` e `source_files`. `pdf_diversi=SI` può indicare versioni diverse o omonimi. File mancanti o non riconosciuti restano separati. Non sovrascrive il CSV originale o un output esistente e non corregge le classificazioni.

## Pipeline Ollama alternativa

```sh
ollama pull qwen3:8b
python -m cv_parser.legacy.create_model
python -m cv_parser.legacy.contexts -i "raw_data/ready text" -ojson raw_data/output/legacy/occurrences.json
python -m cv_parser.legacy.ollama_parser -i raw_data/output/legacy/occurrences.json -ojson raw_data/output/legacy/education.json
```

Richiede il server Ollama attivo. Il filtro conserva le sezioni di formazione riconosciute, altrimenti finestre unite attorno alle parole chiave, infine il testo completo come ripiego. Il modello locale restituisce un solo corso per risposta e può perdere titoli multipli. I checkpoint consentono la ripresa con input e modello invariati.

## Struttura dei sorgenti

Il comando principale è `extract_education.py`; il codice importabile è raccolto in `cv_parser/`, con nomi Python uniformi. Le utility si avviano con `python -m`, non direttamente dal loro percorso.

| Percorso | Funzione |
| --- | --- |
| `extract_education.py` | Avvia la pipeline OpenAI; mantiene il comando principale esistente. |
| `cv_parser/remote_batch.py` | Prepara, invia e raccoglie i lavori OpenAI Batch. |
| `cv_parser/batch.py` | Gestisce batch, fingerprint, stato incrementale, errori e CSV. |
| `cv_parser/openai.py` | Contiene il prompt, la chiamata API e la validazione della risposta. |
| `cv_parser/models.py` | Definisce lo schema Pydantic e le categorie formative. |
| `cv_parser/documents.py` | Legge testi o applica OCR e conversione ai PDF. |
| `cv_parser/pdf_text.py` | Converte i PDF con pdftotext, anche come comando batch. |
| `cv_parser/tools/count_pdf_tokens.py` | Conta i token di PDF, prompt e schema con report incrementale. |
| `cv_parser/tools/download_cvs.py` | Scarica i CV dai link e registra i fallimenti. |
| `cv_parser/tools/extract_links.py` | Estrae tutti i link CV dai sei dataset JSON DAIT 2022. |
| `cv_parser/tools/remove_duplicates.py` | Trova o elimina copie identiche per SHA-256. |
| `cv_parser/tools/remove_duplicate_pdfs.py` | Trova o elimina PDF duplicati per SHA-256 senza metadati. |
| `cv_parser/tools/merge_duplicate_cvs.py` | Consolida il CSV delle copie identiche dei CV. |
| `cv_parser/legacy/contexts.py` | Seleziona i passaggi per la pipeline Ollama. |
| `cv_parser/legacy/create_model.py` | Crea il modello Ollama personalizzato. |
| `cv_parser/legacy/ollama_parser.py` | Analizza i passaggi con Ollama e salva il JSON. |
| `cv_parser/legacy/models.py` | Schemi JSON della pipeline Ollama. |
| `scripts/ocr_all_pdfs.sh` | Avvia l’OCR incrementale e il recupero forzato. |
| `cv_parser/tools/ocr_pdfs.py` | Riusa output validi, controlla il testo, riprova i fallimenti e registra stato e log. |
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
├── assets/                       # link ai CV e dataset universitari
├── cv/                           # PDF originali scaricati
├── ocr/
│   ├── ready_for_pdf2text/        # unico input della prossima conversione PDF → testo
│   ├── forced_success/           # OCR forzati riusciti, presenti anche nella cartella pronta
│   ├── failed_after_force/       # collegamenti agli originali falliti anche dopo il tentativo forzato
│   ├── rejected_outputs/         # output vuoti, illeggibili o sostituiti, conservati per verifica
│   └── history/                  # precedenti OCR problematici e output senza originale corrente
├── ready text/                   # testi già estratti; non rigenerati dal solo passaggio OCR
├── text_review/                  # vecchi testi dei tentativi di recupero
├── recovery/                     # prove di riparazione; partial/ contiene quattro recuperi con contenuto
└── output/
    ├── database/                 # CSV e relativi .csv.state.json per la ripresa
    ├── reports/
    │   ├── ocr/                  # stato, riepilogo, fallimenti standard e dopo il forzato
    │   ├── deduplication/        # report dei duplicati
    │   ├── pdf_validation/       # controlli di leggibilità dei PDF
    │   ├── pdf_recovery/         # tentativi e risultati delle riparazioni
    │   ├── tokens/               # conteggi token
    │   └── organization/         # manifest degli spostamenti con hash di verifica
    ├── logs/                     # log download e OCR, separati per modalità
    ├── experiments/              # confronti PDF → testo, incluso il test di layout
    └── archive/                  # metadati e prove precedenti
```

Il codice usa questi percorsi predefiniti. I CSV e gli stati sono stati spostati senza modificarne il contenuto: per riprendere un’estrazione usa il nuovo percorso sotto `output/database/`, lo stesso input e lo stesso modello. I report e i log storici possono riportare i vecchi percorsi; i manifest in `reports/organization/` descrivono gli spostamenti.

I link e i dataset sotto `raw_data/assets/` sono dati locali e non vengono distribuiti con un nuovo clone. Genera `raw_data/assets/cv_links.txt` dai sei dataset JSON DAIT prima di eseguire il download:

```sh
python -m cv_parser.tools.extract_links -o raw_data/assets/cv_links.txt
```

Anche `.venv/`, `.env` e i file di stato sono ignorati. Mantieni gli output personalizzati dentro `raw_data/` per escluderli da Git; non pubblicare chiavi o CV. I dati già pubblicati restano nella cronologia Git: spostarli in una cartella ignorata non cancella la cronologia.

```sh
python -m unittest discover -s tests -v
```

I test usano risposte API simulate: verificano il codice e i formati, non la precisione del modello sui CV reali.
