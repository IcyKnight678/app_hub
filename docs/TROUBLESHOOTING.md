# Troubleshooting

Common issues, error patterns, and fixes for App Hub services.

---

## General / Startup

### `ModuleNotFoundError` when starting the app
- Ensure virtual environment is activated: `source venv/bin/activate`
- Install dependencies: `pip install -r requirements.txt`
- If a specific module is missing (e.g., `flask_session`), install it individually: `pip install Flask-Session`

### Playwright browser not found
```bash
playwright install chromium
```
This is required for all scraping services. If you get `browser_type.launch` errors, the browser binaries are missing.

### `GEMINI_API_KEY` not set
- Create a `.env` file in the project root with: `GEMINI_API_KEY=your_key_here`
- Services that need it: `cursive_reader`, `bursa`, and HRDC T3 `name_editor`
- Error pattern: `google.api_core.exceptions.PermissionDenied` or `google.generativeai` errors

### Port 5555 already in use
- Another instance may be running. Kill it: `lsof -i :5555` then `kill <PID>`
- Or change the port in `app.py` line 54

---

## Scraping Services (Playwright)

### `playwright._impl._api_types.Error: Browser closed unexpectedly`
- **Cause:** Chromium crashed, often due to insufficient memory or display server issues on headless servers
- **Fix:** Ensure `headless=True` is set (it is by default). On Linux servers without a display, you may need:
  ```bash
  apt-get install libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libxkbcommon0 libxcomposite1 libxdamage1 libxrandr2 libgbm1 libpango-1.0-0 libasound2
  ```

### Timeout errors when scraping LPEPH / Malaysian Bar / KPKT
- **Cause:** Target websites are slow or blocking automated requests
- **Fix:** Increase `timeout` in Playwright `page.goto()` or `page.wait_for_selector()` calls
- These services use `page.wait_for_selector()` with default timeouts. Check the individual service file to adjust

### `playwright_stealth` import errors
- Install: `pip install playwright-stealth`
- Used by: `contact_details`, `bursa`, `ren_scraper`

### Captcha / bot detection issues
- `contact_details` and `bursa` use `playwright_stealth` to evade detection
- If sites start blocking, stealth signatures may need updating: `pip install --upgrade playwright-stealth`
- For LPEPH sites, the scraping uses headless Chromium directly without stealth

---

## File I/O Issues

### `FileNotFoundError` for Word templates
- JD14 template must exist at: `word_template/JD14_Company.docx`
- T3 template must exist at: `word_template/T3_Company.docx`
- Cursive template must exist at: `Cursiv reader/files/CursiveTemp.docx`
- Paths are configured in `services/config.py`

### Upload directory does not exist
- The app expects these directories to exist at runtime:
  ```
  uploaded_files/
  uploads/
  output/
  output/kpkt/
  processed/
  processed/register_text/
  t3_uploaded_temp/
  t3_generated_temp/
  flask_session/
  ```
- `services/utils/file_manager.py` has a `create_directory()` function that creates directories if missing, but some services write directly without using it

### Session data lost after restart
- `ren_firm`, `ren_scraper`, and `negotiator_state` store scraped data in Flask session (`flask_session/` directory)
- Restarting the app clears session data
- Users must re-scrape after a server restart

### `PermissionError` writing to directories
- Check write permissions on `uploads/`, `output/`, `processed/`, `t3_uploaded_temp/`, `t3_generated_temp/`, `uploaded_files/`
- Run: `chmod -R 755 uploads/ output/ processed/ t3_uploaded_temp/ t3_generated_temp/ uploaded_files/`

---

## Google Gemini / AI Issues

### `google.api_core.exceptions.InvalidArgument: API key not valid`
- Check `.env` file has a valid `GEMINI_API_KEY`
- Verify key at https://aistudio.google.com/apikey

### Gemini rate limiting (`429 Too Many Requests`)
- `cursive_reader` sends many images per request; `bursa` runs Gemini in a subprocess per company
- If batch processing large files, consider adding delays between API calls
- The `cursive_reader` processes feedback forms sequentially through Gemini

### HRDC T3: SPR Semakan CAPTCHA solving fails
- `name_editor.py` uses Gemini to solve CAPTCHAs from the SPR Semakan website
- If SPR changes their CAPTCHA format, the AI may fail to solve them
- Check `Sub/captcha_image/` for saved CAPTCHA images to debug

---

## Specific Service Issues

### BOVAEP: Scraping returns empty results
- LPEPH website may have changed their HTML structure
- Check `bis.lpeph.gov.my` manually and compare with selectors in `services/bovaep.py`
- The ProcessPoolExecutor (4 workers) can sometimes overwhelm the site; try reducing workers

### Cursive Reader: Poor OCR results
- Image quality is critical for handwriting OCR
- Ensure feedback forms are scanned at high resolution
- Gemini `gemini-2.5-flash` model handles handwriting; if quality drops, check if Google updated model behavior

### Lawyer Scraper: Incomplete results
- The Malaysian Bar directory may have pagination limits
- Workers split pages across 4 threads; check if some pages are timing out
- Look for timeout errors in `app.log`

### Contact Details: No results found
- DuckDuckGo may be blocking searches (they throttle automated queries)
- The stealth plugin helps but doesn't guarantee access
- Consider adding delays between searches if running large batches
- Malaysian phone regex may miss non-standard formats

### Register Text: Phone numbers truncated
- The service uses `pdfplumber` bounding boxes to preserve leading zeros
- If numbers are still wrong, check the PDF table structure — some PDFs may not have extractable tables
- `pdfplumber` depends on the PDF having proper table structure; scanned images won't work

### Bursa: Missing company details
- Some Bursa listings may have changed their website structure
- LinkedIn search is optional (controlled by `linkedin_profiles` form field)
- Business categorization via Gemini may not be accurate for niche companies

---

## Logging

- Application logs go to `app.log` (configured in `services/config.py`)
- Log level is `INFO` by default; change to `DEBUG` in `config.py` for more detail
- Check logs with:
  ```bash
  tail -f app.log
  ```

## Quick Diagnosis Checklist

When a service is not working, check these in order:

1. Is the app running? (`curl http://localhost:5555/`)
2. Are virtual env and dependencies installed? (`pip list | grep -i flask`)
3. Is Playwright installed? (`playwright install chromium`)
4. Is `.env` configured with `GEMINI_API_KEY`?
5. Do upload/output directories exist and have write permissions?
6. Is the target website still accessible and unchanged?
7. Check `app.log` for error details