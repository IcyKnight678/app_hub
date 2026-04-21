# App Hub

A Flask-based automation hub that hosts 11 microservices for web scraping, OCR, document generation, and data enrichment — primarily targeting Malaysian government and regulatory data sources.

## Quick Start

```bash
# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium

# Set required environment variables
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY

# Run the server
python app.py
```

The app runs on **http://0.0.0.0:5555** (debug mode enabled).

## Environment Variables

| Variable | Required | Used By | Description |
|----------|----------|---------|-------------|
| `GEMINI_API_KEY` | Yes | `cursive_reader`, `bursa`, `name_editor` | Google Gemini API key for OCR, CAPTCHA solving, and business categorization |

## Architecture

- **Entry point:** `app.py` — Registers all Flask Blueprints and serves the dashboard
- **Services:** `services/*.py` and `Bursa/bursa.py` — Each is an independent Blueprint module
- **Templates:** `services/templates/<service>/` and `templates/` — HTML frontends
- **Config:** `services/config.py` — Shared paths and logging settings
- **Utilities:** `services/utils/file_manager.py`, `services/python_scripts/` — Helper scripts

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed system flow.

## Services Overview

| Service | URL Prefix | Source File | External Source | What It Does |
|---------|-----------|-------------|-----------------|--------------|
| BOVAEP Checker | `/bovaep` | `services/bovaep.py` | `bis.lpeph.gov.my` | Look up member/negotiator registration data from LPEPH |
| Cursive Reader | `/cursive_reader` | `services/cursive_reader.py` | Google Gemini | OCR handwritten feedback forms, generate assessment docs |
| HRDC Generator | `/hrdc` | `services/hrdc.py` | (local) | Generate JD14 & T3 Word documents from Excel data |
| Lawyer Scraper | `/lawyer` | `services/lawyer.py` | Malaysian Bar directory | Scrape lawyer records by state |
| REN Firm Scraper | `/ren_firm` | `services/ren_firm.py` | `bis.lpeph.gov.my` | Scrape real estate firm data by state |
| Contact Details | `/contact_details` | `services/contact_details.py` | DuckDuckGo | Find phone/email for firms via web search |
| REN Scraper | `/ren_scraper` | `services/ren_scraper.py` | `bis.lpeph.gov.my` | Scrape negotiator data by REN number range |
| Bursa Malaysia | `/bursa` | `Bursa/bursa.py` | Bursa + DuckDuckGo + Gemini | Scrape company listings, enrich with contacts/LinkedIn/AI categorization |
| KPKT Directory | `/kpkt` | `services/kpkt.py` | `edirektori.kpkt.gov.my` | Scrape government staff directory with OCR for emails |
| Register Text | `/register_text` | `services/register_text.py` | (local PDF) | Extract tables from BOVAEP register PDFs to CSV |
| Negotiator State | `/negotiator_state` | `services/negotiator_state.py` | `bis.lpeph.gov.my` | Identify Malaysian state from firm address |

See [docs/SERVICES.md](docs/SERVICES.md) for full route details and parameters.

## Direct Pages

| Route | Template | Description |
|-------|----------|-------------|
| `/` | `index.html` | Main dashboard |
| `/scraping` | `scraping.html` | Scraping services page |
| `/rag` | `RAG.html` | RAG service launch page |
| `/upload` | `upload.html` | n8n webhook upload page |

## Directory Structure

```
app_hub/
├── app.py                    # Main entry point (Flask app, port 5555)
├── requirements.txt          # Python dependencies
├── .env                      # Environment variables (GEMINI_API_KEY)
├── services/
│   ├── config.py             # Shared config (paths, logging)
│   ├── bovaep.py             # BOVAEP Checker service
│   ├── cursive_reader.py    # Feedback form OCR service
│   ├── hrdc.py               # HRDC document generator
│   ├── lawyer.py             # Lawyer directory scraper
│   ├── ren_firm.py           # REN Firm scraper
│   ├── ren_scraper.py        # REN Negotiator range scraper
│   ├── contact_details.py    # Contact details finder
│   ├── kpkt.py               # KPKT directory scraper
│   ├── register_text.py      # PDF-to-CSV extractor
│   ├── negotiator_state.py   # Negotiator state identifier
│   ├── utils/
│   │   └── file_manager.py   # File operations utility
│   ├── python_scripts/
│   │   ├── generate_docs.py           # JD14 Word doc generator
│   │   ├── generate_training_docs.py  # T3 Word doc generator
│   │   ├── name_editor.py             # NRIC name verification
│   │   ├── read_excel.py              # Excel reader utility
│   │   └── get_excel_columns.py       # Excel column inspector
│   └── templates/            # HTML templates per service
├── Bursa/
│   ├── bursa.py              # Bursa Malaysia scraper service
│   └── templates/bursa/      # Bursa HTML templates
├── templates/                # Top-level HTML pages (dashboard, etc.)
├── static/                   # Static assets
├── word_template/            # Word document templates (JD14, T3)
├── uploaded_files/           # JD14 Excel uploads
├── t3_uploaded_temp/         # T3 Excel uploads
├── t3_generated_temp/        # T3 generated documents
├── uploads/                  # General file uploads
├── output/                   # General output directory
├── processed/                # Processed file output
├── flask_session/            # Flask server-side session storage
└── docs/                     # Documentation
```

## Troubleshooting

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for common issues and fixes.