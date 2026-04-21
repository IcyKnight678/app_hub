# Architecture

System design, data flow, and key design decisions for App Hub.

---

## High-Level Architecture

```
                          ┌─────────────────────┐
                          │    User Browser      │
                          └──────────┬──────────┘
                                     │ HTTP
                          ┌──────────▼──────────┐
                          │   Flask App (app.py) │
                          │   Port 5555          │
                          │   Debug Mode        │
                          └──────────┬──────────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │                │                 │
           ┌────────▼──────┐ ┌──────▼───────┐ ┌───────▼────────┐
           │  Direct Routes│ │  Blueprints  │ │  Flask-Session │
           │  / /scraping  │ │  /service/*  │ │  (filesystem)  │
           │  /rag /upload │ │              │ │                │
           └───────────────┘ └──────┬───────┘ └────────────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │         │          │         │          │
     ┌────────▼──┐ ┌───▼────┐ ┌──▼───┐ ┌───▼────┐ ┌──▼────────┐
     │ Scraping  │ │  OCR   │ │ Doc  │ │  AI   │ │ Extract   │
     │ Services  │ │Service │ │ Gen  │ │Services│ │ Services  │
     └───────────┘ └────────┘ └──────┘ └────────┘ └───────────┘
              │         │         │         │          │
              ▼         ▼         ▼         ▼          ▼
     ┌─────────────────────────────────────────────────────────┐
     │              External Dependencies                      │
     │  Playwright  │  Gemini API  │  Websites  │  Templates  │
     └─────────────────────────────────────────────────────────┘
```

---

## Service Categories

### Scraping Services (Playwright-based)
These launch headless Chromium browsers to scrape external websites.

| Service | Concurrency Model | Workers | Target Site |
|---------|------------------|---------|-------------|
| BOVAEP | `ProcessPoolExecutor` | 4 | `bis.lpeph.gov.my` |
| Lawyer | `ThreadPoolExecutor` | 4 | Malaysian Bar |
| REN Firm | Sequential (within) | 1 | `bis.lpeph.gov.my` |
| REN Scraper | Async Playwright | 4 | `bis.lpeph.gov.my` |
| Contact Details | `multiprocessing.Pool` | 4 | DuckDuckGo → target site |
| Negotiator State | Async Playwright | 4 | `bis.lpeph.gov.my` |
| Bursa | Async Playwright | concurrent | Bursa + DuckDuckGo |
| KPKT | Sequential | 1 | KPKT e-Directory |

**Key pattern:** Most scraping services use parallel workers (4) to speed up batch processing. The `bis.lpeph.gov.my` site is scraped by 4 different services.

### AI Services (Google Gemini)
| Service | Model | Purpose |
|---------|-------|---------|
| Cursive Reader | `gemini-2.5-flash` | OCR handwriting, extract structured data |
| Bursa | `gemini-1.5-flash` | Business categorization |
| Name Editor (HRDC T3) | `gemini-1.5-flash` | CAPTCHA solving for SPR Semakan |

### Document Generation Services
| Service | Template | Output |
|---------|----------|--------|
| HRDC JD14 | `word_template/JD14_Company.docx` | ZIP of Word docs |
| HRDC T3 | `word_template/T3_Company.docx` | ZIP of Word docs |
| Cursive Reader | `Cursiv reader/files/CursiveTemp.docx` | ZIP of Word docs |

### OCR / Extraction Services
| Service | Library | Purpose |
|---------|---------|---------|
| KPKT | `pytesseract` | OCR email images from base64 |
| Register Text | `pdfplumber` | Extract tables from PDF |
| Cursive Reader | `pdf2image` + Gemini | Convert PDF to images, then AI OCR |

---

## Data Flow Patterns

### Pattern 1: Upload → Process → Download
Most services follow this pattern:

```
User → Upload file (Excel/PDF/images)
     → Server processes file (scrape/AI/extract)
     → Server generates output (Excel/Word/ZIP)
     → User downloads result
```

Used by: BOVAEP, HRDC, Register Text, Negotiator State, Contact Details, KPKT

### Pattern 2: Scrape → Session → Download
Some services store results in session between requests:

```
User → Trigger scrape (form submission)
     → Server stores results in Flask session
     → User views results on page
     → User clicks download
     → Server reads session, generates Excel, sends download
```

Used by: REN Firm, REN Scraper, Negotiator State

### Pattern 3: Two-Step Process (Cursive Reader)
```
Step 1: Upload feedback images + participant PDF → AI processing → verification Excel
Step 2: Upload verified Excel → generate Word documents → ZIP download
```

### Pattern 4: Three-Step Process (HRDC T3)
```
Step 1: Upload Excel → saved to temp directory
Step 2: Check/verify (runs name_editor.py with SPR lookup + CAPTCHA solving)
Step 3: Generate T3 docs from checked data → ZIP download
```

---

## File System Layout

### Input/Output Directories

| Directory | Used By | Purpose |
|-----------|---------|---------|
| `uploaded_files/` | HRDC JD14 | JD14 Excel uploads |
| `t3_uploaded_temp/` | HRDC T3 | T3 Excel uploads |
| `t3_generated_temp/` | HRDC T3 | T3 generated documents |
| `uploads/` | BOVAEP, Cursive Reader, Contact Details, Register Text | General file uploads |
| `output/` | BOVAEP, KPKT | General output directory |
| `output/kpkt/` | KPKT | KPKT Excel output |
| `processed/` | Register Text | Processed CSV output |
| `processed/register_text/` | Register Text | Register text CSV files |
| `flask_session/` | Flask | Server-side session storage |

### Template Files

| File | Used By | Purpose |
|------|---------|---------|
| `word_template/JD14_Company.docx` | HRDC JD14 | Word template for JD14 claims |
| `word_template/T3_Company.docx` | HRDC T3 | Word template for T3 training claims |
| `Cursiv reader/files/CursiveTemp.docx` | Cursive Reader | Word template for feedback assessments |

### Configured Paths (`services/config.py`)

```python
WORD_TEMPLATE_DIR = "word_template"
JD14_UPLOAD_DIRECTORY = "uploaded_files"
JD14_GENERATED_DOCS_DIRECTORY = "word_template/Generated Documents"
JD14_ZIP_FILE_PATH = "generated_documents.zip"
T3_UPLOAD_TEMP_DIR = "t3_uploaded_temp"
T3_GENERATED_TEMP_DIR = "t3_generated_temp"
T3_ZIP_FILE_NAME = "t3_generated_documents.zip"
LOG_FILE_PATH = "app.log"
```

---

## Key Design Decisions

### Blueprint Architecture
Each service is an isolated Flask Blueprint registered at a URL prefix. This allows services to be independently maintained — adding a new service only requires creating a new Blueprint file and registering it in `app.py`.

### Mixed Sync/Async
- Most services use **synchronous** Playwright (the default)
- `ren_scraper` and `negotiator_state` use **async** Playwright for concurrent scraping
- `bursa` uses **async** Playwright internally but is called from a sync Flask route via `asyncio.run()`
- HRDC T3 uses `asyncio.run()` for the SPR name checking step

### Session vs. File-based State
- Services that produce large datasets (REN Firm, REN Scraper, Negotiator State) store results in Flask filesystem sessions
- Services that produce files (BOVAEP, KPKT, Bursa) write directly to disk and serve downloads
- Session data is lost on server restart — a limitation for production use

### Parallel Processing
- `ProcessPoolExecutor` is used by BOVAEP (isolates Playwright browsers in separate processes)
- `ThreadPoolExecutor` is used by Lawyer Scraper (shared browser context, lighter weight)
- `multiprocessing.Pool` is used by Contact Details (CPU + I/O bound)
- Async workers are used by REN Scraper, Negotiator State, and Bursa (I/O bound web scraping)
- Bursa runs Gemini classification in a **separate process** (`ProcessPoolExecutor`) to avoid blocking the async event loop

### Standalone Sub-projects
Several directories contain standalone versions of services with their own virtual environments:
- `Bovaep/BOVAEPCheck/` — Standalone BOVAEP (port 5001)
- `HRDC/` — Standalone HRDC app
- `Cursiv reader/` — Standalone cursive reader
- `Lawyers/` — Standalone lawyer scraper
- `REN Scraper/` — Standalone REN scraper
- `REN_Firm/` — Standalone REN firm scraper

These were developed independently and later integrated into the main hub as Blueprint modules. They can still be run standalone if needed.

### External Dependency Risks
All scraping services depend on external websites that may change structure:

| Site | Risk | Affected Services |
|------|------|-------------------|
| `bis.lpeph.gov.my` | Medium — government site, relatively stable but may update | bovaep, ren_firm, ren_scraper, negotiator_state |
| `legaldirectory.malaysianbar.org.my` | Medium — redesigns possible | lawyer |
| `edirektori.kpkt.gov.my` | Medium — government directory | kpkt |
| `bursamalaysia.com` | High — frequently updates design | bursa |
| `duckduckgo.com` | High — actively blocks scrapers | contact_details, bursa |

If a target site changes its HTML structure, the corresponding scraper selectors will need updating. Check the service file for CSS selectors and page interaction logic.