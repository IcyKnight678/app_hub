# Services Reference

Detailed documentation for each service in App Hub, including all routes, parameters, external dependencies, and data flow.

---

## BOVAEP Checker

**Source:** `services/bovaep.py`
**URL Prefix:** `/bovaep`
**External Site:** `https://bis.lpeph.gov.my/search`

Scrapes the LPEPH website for member or negotiator registration data. Uploads an Excel with IDs, scrapes data for each, and returns an enriched Excel.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/bovaep/` | GET | `index()` | Renders the BOVAEP search page |
| `/bovaep/process` | POST | `process()` | Upload Excel, scrape LPEPH, return enriched Excel |

### `/bovaep/process` Details

**Request:** Multipart form
- `file` — `.xlsx` file with ID column
- `search_type` — `member` or `negotiator`

**Flow:**
1. Upload Excel to `uploads/`
2. Read IDs from Excel using openpyxl
3. For each ID, launch headless Chromium via Playwright (4 workers via `ProcessPoolExecutor`)
4. Navigate to LPEPH search, extract name and registration number
5. Write results back to Excel, add name/reg columns
6. Return updated Excel as download; delete uploaded file

**Key Files:**
- Upload: `uploads/`
- Output: `output/`

---

## Cursive Reader (Feedback Form OCR)

**Source:** `services/cursive_reader.py`
**URL Prefix:** `/cursive_reader`
**External API:** Google Gemini (`gemini-2.5-flash`)

Two-step service: (1) OCR handwritten feedback forms and extract structured data, (2) generate Word assessment documents from verified data.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/cursive_reader/` | GET | `index()` | Renders the upload page |
| `/cursive_reader/upload` | POST | `upload_file()` | Step 1: OCR feedback forms + participant list, return verification Excel |
| `/cursive_reader/generate_docs` | POST | `generate_docs()` | Step 2: Generate Word docs from verified Excel |

### `/cursive_reader/upload` Details

**Request:** Multipart form
- `feedback_files[]` — One or more image/PDF files of handwritten feedback forms
- `participant_list` — PDF file with course participant information

**Flow:**
1. Convert PDF pages to images using `pdf2image`
2. Send each feedback image to Gemini for OCR: extracts ratings (1-5), text comments, and names
3. Extract course info from participant list PDF via Gemini
4. Match feedback names to companies using Malaysian name normalization (handles BT/Binti, A/L, A/P, @ aliases, titles)
5. Return Excel with sheets: `Course_Info` and `Feedback_Data`

### `/cursive_reader/generate_docs` Details

**Request:** Multipart form
- Verified Excel file (from step 1)

**Flow:**
1. Read verified Excel data
2. Tally ratings per company and overall
3. Generate Word documents from template `Cursiv reader/files/CursiveTemp.docx`
4. Create one "Public Training" summary doc and one per-company summary doc
5. Return all docs as a ZIP file

**Key Files:**
- Template: `Cursiv reader/files/CursiveTemp.docx`
- Temp output: `uploads/temp_output/`

---

## HRDC Document Generator

**Source:** `services/hrdc.py`
**URL Prefix:** `/hrdc`
**Delegates to:** `services/python_scripts/generate_docs.py` (JD14), `services/python_scripts/generate_training_docs.py` (T3), `services/python_scripts/name_editor.py` (NRIC verification)

Generates JD14 grant claim forms and T3 training claim forms from Excel data, using Word templates. T3 flow includes NRIC name verification via SPR Semakan website with CAPTCHA solving.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/hrdc/` | GET | `index()` | Renders the HRDC main page |
| `/hrdc/upload` | POST | `upload_excel_file()` | Upload JD14 Excel file |
| `/hrdc/generate` | POST | `generate_documents_route()` | Generate JD14 Word documents from uploaded Excel |
| `/hrdc/download` | GET | `download_documents_route()` | Download JD14 generated ZIP |
| `/hrdc/t3/generate_upload` | POST | `upload_t3_excel_file()` | Upload T3 Excel file |
| `/hrdc/t3/check_file` | POST | `check_t3_excel_file()` | Validate T3 Excel by running NRIC name verification |
| `/hrdc/t3/generate` | POST | `generate_t3_documents_endpoint()` | Generate T3 Word documents |
| `/hrdc/t3/download/<zip_filename>` | GET | `download_t3_documents(zip_filename)` | Download T3 generated ZIP |

### JD14 Flow
1. Upload Excel via `/hrdc/upload`
2. Generate JD14 documents via `/hrdc/generate` (uses `word_template/JD14_Company.docx`)
3. Download ZIP via `/hrdc/download`

### T3 Flow
1. Upload Excel via `/hrdc/t3/generate_upload`
2. Check/verify names via `/hrdc/t3/check_file` (uses `name_editor.py` to verify NRIC names on SPR Semakan with Gemini CAPTCHA solving)
3. Generate T3 documents via `/hrdc/t3/generate` (uses `word_template/T3_Company.docx`)
4. Download ZIP via `/hrdc/t3/download/<zip_filename>`

**Key Files:**
- JD14 template: `word_template/JD14_Company.docx`
- JD14 upload dir: `uploaded_files/`
- JD14 output dir: `word_template/Generated Documents/`
- JD14 ZIP: `generated_documents.zip`
- T3 template: `word_template/T3_Company.docx`
- T3 upload dir: `t3_uploaded_temp/`
- T3 output dir: `t3_generated_temp/`
- T3 ZIP: `t3_generated_temp/t3_generated_documents.zip`

**Config:** Paths are defined in `services/config.py`

---

## Lawyer Scraper

**Source:** `services/lawyer.py`
**URL Prefix:** `/lawyer`
**External Site:** `https://legaldirectory.malaysianbar.org.my`

Scrapes the Malaysian Bar legal directory for lawyer records by state.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/lawyer/` | GET | `index()` | Renders the lawyer scraper page with state dropdown |
| `/lawyer/scrape` | POST | `scrape()` | Scrape lawyers by state, return JSON array |
| `/lawyer/download` | POST | `download()` | Convert JSON data to Excel and download |

### `/lawyer/scrape` Details

**Request:** Form field `state` (Malaysian state name)

**Flow:**
1. Launch 4 parallel Playwright browser workers via `ThreadPoolExecutor`
2. Each worker processes a chunk of result pages
3. Extract: name, firm, address, phone, fax, email
4. Return JSON array of lawyer records

### `/lawyer/download` Details

**Request:** JSON body with `data` (array of lawyer records) and `state` (string)

**Flow:** Converts provided data to Excel using pandas, returns as download.

---

## REN Firm Scraper

**Source:** `services/ren_firm.py`
**URL Prefix:** `/ren_firm`
**External Site:** `https://bis.lpeph.gov.my/search?category=firm`

Scrapes LPEPH for real estate firm data by Malaysian state.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/ren_firm/` | GET/POST | `index()` | GET: render page; POST: scrape firms by state |
| `/ren_firm/download` | GET | `download_excel()` | Download scraped firm data as Excel |

### Flow
1. Select state from dropdown (maps 16 states to IDs 1-16)
2. Scrape all paginated results from LPEPH
3. Store data in Flask session
4. Display paginated results (20 per page)
5. Download as `firm_data.xlsx`

**Note:** Data is stored in Flask session (`session['scraped_data']`). Server restart clears it.

---

## Contact Details Finder

**Source:** `services/contact_details.py`
**URL Prefix:** `/contact_details`

Takes an Excel file with firm names, searches DuckDuckGo for each firm's website, then scrapes the site for phone numbers and emails.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/contact_details/` | GET/POST | `index()` | GET: render page; POST: process Excel and return enriched file |

### Flow
1. Upload `.xlsx` with a `Name` column containing firm names
2. For each firm: search DuckDuckGo using Playwright stealth mode
3. Follow top result to the firm's website
4. Scrape the site and any "Contact" page for phone numbers and emails
5. Add columns: `Contact_1`, `Contact_2`, `Contact_3`, `Email_1`, `Email_2`, `Email_3`
6. Phone regex filters for Malaysian numbers (start with `0` or `6`, length 8-15)
7. Returns enriched Excel as download

**Note:** Uses `playwright_stealth` to avoid bot detection. Runs 4 workers via `multiprocessing.Pool`.

---

## REN Negotiator Scraper

**Source:** `services/ren_scraper.py`
**URL Prefix:** `/ren_scraper`
**External Site:** `https://bis.lpeph.gov.my/search?category=negotiator`

Scrapes negotiator data from LPEPH by REN number range using async Playwright.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/ren_scraper/` | GET | `index()` | Renders start/end REN number form (inline template) |
| `/ren_scraper/scrape` | POST | `scrape()` | Scrape negotiators in REN number range |
| `/ren_scraper/download` | GET | `download_excel()` | Download results as Excel |

### `/ren_scraper/scrape` Details

**Request:** Form fields `start_ren` and `end_ren`

**Flow:**
1. For each REN number in range, launch async Playwright with stealth plugin
2. Uses 4 parallel async workers
3. Extract negotiator details from LPEPH
4. Store results in session, render results page (inline template)

**Note:** Templates are inline (`render_template_string`), not separate HTML files.

---

## Bursa Malaysia

**Source:** `Bursa/bursa.py`
**URL Prefix:** `/bursa`
**External Sites:** `bursamalaysia.com`, DuckDuckGo, Google Gemini (`gemini-1.5-flash`)

Scrapes Bursa Malaysia listed company data, enriches with contact details, LinkedIn profiles, and AI business categorization.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/bursa/` | GET | `index()` | Renders the Bursa scraper page |
| `/bursa/scrape` | POST | `bursa_scraper()` | Scrape and enrich company data |
| `/bursa/download/<filename>` | GET | `download_file(filename)` | Download generated Excel |

### `/bursa/scrape` Details

**Request:** Form fields
- `market` — `main_market`, `ace_market`, or `leap_market`
- `range_start`, `range_end` — page range to scrape
- `linkedin_profiles` — whether to search LinkedIn
- `linkedin_query` — custom LinkedIn search query

**Flow:**
1. Scrape Bursa Malaysia listed companies (paginated DataTables) via Playwright stealth
2. For each company, concurrently:
   - Search DuckDuckGo for company website; scrape for emails, phones, addresses
   - Search DuckDuckGo for LinkedIn profiles
   - Classify business category using Gemini AI (runs in `ProcessPoolExecutor` to avoid blocking async loop)
3. Save results to timestamped Excel file in `Bursa/` directory
4. Return download URL as JSON

---

## KPKT Directory Scraper

**Source:** `services/kpkt.py`
**URL Prefix:** `/kpkt`
**External Site:** `https://edirektori.kpkt.gov.my`

Scrapes KPKT government staff directory, including OCR of embedded email images.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/kpkt/` | GET | `index()` | Renders the KPKT scraper page |
| `/kpkt/scrape` | POST | `scrape()` | Scrape directory for a department |
| `/kpkt/download/<filename>` | GET | `download_file(filename)` | Download generated Excel |

### `/kpkt/scrape` Details

**Request:** JSON body `{ "department_id": "<id>" }`

**Flow:**
1. Launch Playwright headless Chromium
2. Navigate to KPKT e-Directory for given department
3. Parse panels/tables with BeautifulSoup
4. For email fields: decode base64 inline images, run OCR with pytesseract
5. Build DataFrame, save to `output/kpkt/<filename>.xlsx`
6. Return JSON with scraped data and filename

---

## Register Text (PDF to CSV)

**Source:** `services/register_text.py`
**URL Prefix:** `/register_text`

Extracts structured table data from BOVAEP register PDFs and converts to CSV.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/register_text/` | GET/POST | `index()` | GET: render page; POST: process PDF, redirect to download |
| `/register_text/download/<filename>` | GET | `download_file(filename)` | Download processed CSV |

### Flow
1. Upload `.pdf` file
2. Use `pdfplumber` to extract tables from each page
3. Correct phone number formatting by using cell bounding boxes for raw text (avoids numeric truncation of leading zeros)
4. Parse the 6th column (Contact) to separate phone/fax/email
5. Output cleaned CSV to `processed/register_text/`

**Key detail:** Uses `pdfplumber`'s bounding box extraction to preserve phone number leading zeros that would otherwise be lost in numeric conversion.

---

## Negotiator State Enricher

**Source:** `services/negotiator_state.py`
**URL Prefix:** `/negotiator_state`
**External Site:** `https://bis.lpeph.gov.my/search`

Identifies the Malaysian state from LPEPH firm addresses. Processes Excel with firm data, scrapes each firm's address, and adds a `State` column.

### Routes

| Route | Method | Function | Description |
|-------|--------|----------|-------------|
| `/negotiator_state/` | GET/POST | `upload_and_process_file()` | GET: render page; POST: process Excel |
| `/negotiator_state/download` | GET | `download_file()` | Download processed Excel |

### Flow
1. Upload `.xlsx` with a `Firm` column (format: `"Firm Name (VE (1) XXXX)"`)
2. Parse each firm entry to extract name and registration number (handles nested parentheses)
3. For each firm, search LPEPH via async Playwright (4 workers) and extract address
4. Match address against predefined Malaysian state names using regex
5. Add `State` column to DataFrame
6. Store in session, render success template
7. Download as `processed_negotiator_data.xlsx`

**Note:** Session data is cleared after download.

---

## Dependency Quick Reference

| External site | Services that use it |
|---------------|---------------------|
| `bis.lpeph.gov.my` | `bovaep`, `ren_firm`, `ren_scraper`, `negotiator_state` |
| `legaldirectory.malaysianbar.org.my` | `lawyer` |
| `edirektori.kpkt.gov.my` | `kpkt` |
| `bursamalaysia.com` | `bursa` |
| `duckduckgo.com` | `contact_details`, `bursa` |
| Google Gemini API | `cursive_reader`, `bursa`, `name_editor` (via hrdc) |
| SPR Semakan | `name_editor` (via hrdc T3 check) |