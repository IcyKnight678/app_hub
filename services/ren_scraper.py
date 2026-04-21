import io
import pandas as pd
import asyncio
from flask import Blueprint, request, render_template_string, send_file, session, redirect, url_for
from playwright.async_api import async_playwright
from tqdm.asyncio import tqdm

# --- Flask Blueprint Setup ---
ren_scraper_bp = Blueprint('ren_scraper', __name__,
                           template_folder='templates',
                           static_folder='static')

# --- HTML Templates ---
INDEX_TEMPLATE = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>LPEPH Negotiator Scraper</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #f8f9fa; }
        .container { max-width: 800px; }
        .card { margin-top: 2rem; }
    </style>
  </head>
  <body>
    <div class="container">
      <div class="py-5 text-center">
        <h2>LPEPH Negotiator Scraper (Efficient)</h2>
        <p class="lead">Enter a range of REN numbers to scrape the results. The results will be displayed on the next page.</p>
      </div>

      <div class="row">
        <div class="col-md-12">
          <div class="card p-4">
            <h4 class="mb-3">Scraping Range</h4>
            <form action="/ren_scraper/scrape" method="post">
              <div class="row">
                <div class="col-md-6 mb-3">
                  <label for="start_ren" class="form-label">Start REN Number</label>
                  <!-- ## CHANGE 3: Updated placeholder example ## -->
                  <input type="number" class="form-control" id="start_ren" name="start_ren" placeholder="e.g., 10001" required>
                </div>
                <div class="col-md-6 mb-3">
                  <label for="end_ren" class="form-label">End REN Number</label>
                  <!-- ## CHANGE 3: Updated placeholder example ## -->
                  <input type="number" class="form-control" id="end_ren" name="end_ren" placeholder="e.g., 10010" required>
                </div>
              </div>
              <hr class="my-4">
              <button class="w-100 btn btn-primary btn-lg" type="submit">Start Scraping</button>
            </form>
          </div>
        </div>
      </div>
      
      {% if message %}
      <div class="alert alert-danger mt-4" role="alert">
        {{ message }}
      </div>
      {% endif %}

      <footer class="my-5 pt-5 text-muted text-center text-small">
        <p class="mb-1">&copy; 2024 Scraper App</p>
      </footer>
    </div>
  </body>
</html>
"""

RESULTS_TEMPLATE = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Scraping Results</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #f8f9fa; }
        .container { max-width: 1200px; }
        .card { margin-top: 2rem; }
        .table-responsive { max-height: 70vh; }
    </style>
  </head>
  <body>
    <div class="container">
      <div class="py-5 text-center">
        <h2>Scraping Results</h2>
        <p class="lead">{{ message }}</p>
      </div>

      {% if results %}
      <div class="d-flex justify-content-between align-items-center mb-3">
          <a href="/ren_scraper" class="btn btn-secondary">&laquo; Back to Scraper</a>
          <a href="/ren_scraper/download" class="btn btn-success">Download as Excel</a>
      </div>
      <div class="card">
          <div class="card-body">
              <div class="table-responsive">
                  <table class="table table-striped table-hover">
                      <thead class="table-dark" style="position: sticky; top: 0;">
                          <tr>
                              <th>ID</th>
                              <th>REN</th>
                              <th>Name</th>
                              <th>Firm</th>
                              <th>Phone</th>
                              <th>Status</th>
                              <th>Scraping Status</th>
                          </tr>
                      </thead>
                      <tbody>
                      {% for item in results %}
                          <tr>
                              <td>{{ item.ID }}</td>
                              <td>{{ item.REN }}</td>
                              <td>{{ item.Name }}</td>
                              <td>{{ item.Firm }}</td>
                              <td>{{ item.Phone }}</td>
                              <td>{{ item.Status }}</td>
                              <td>{{ item.scraping_status }}</td>
                          </tr>
                      {% endfor %}
                      </tbody>
                  </table>
              </div>
          </div>
      </div>
      {% else %}
        <div class="text-center">
            <a href="/ren_scraper" class="btn btn-secondary">&laquo; Back to Scraper</a>
        </div>
      {% endif %}
    </div>
  </body>
</html>
"""


# --- Corrected Scraping Logic ---
async def scrape_ren_data(page, ren_num):
    """
    Performs a search for a single REN on an already open page.
    """
    ren_str = f"{ren_num:05d}"
    try:
        ren_input_box = page.locator("#inputRegNo")
        search_button = page.locator("button[type='submit']")
        
        await ren_input_box.fill(ren_str)
        await search_button.click()
        
        # ## CHANGE 1: Reverted to a fixed 2-second wait as requested for reliability on this site ##
        await page.wait_for_timeout(3000)

        card_locator = page.locator(".v-list-item__content")
        
        if await card_locator.count() > 0:
            ren = await card_locator.locator(".text-blue").inner_text()
            name = await card_locator.locator(".text-high-emphasis").inner_text()
            firm = (await card_locator.locator("i.bi-building").locator("xpath=..").inner_text()).strip()
            phone = (await card_locator.locator("i.bi-phone").locator("xpath=..").inner_text()).strip()
            status = (await card_locator.locator("i.bi-calendar-check").locator("xpath=..").inner_text()).strip()

            return {
                "ID": ren_num, "REN": ren, "Name": name, "Firm": firm,
                "Phone": phone, "Status": status, "scraping_status": "Found"
            }
        else:
            return {
                "ID": ren_num, "REN": "N/A", "Name": "N/A", "Firm": "N/A",
                "Phone": "N/A", "Status": "N/A", "scraping_status": "Not Found"
            }
    except Exception:
        return {
            "ID": ren_num, "REN": "N/A", "Name": "N/A", "Firm": "N/A",
            "Phone": "N/A", "Status": "N/A", "scraping_status": "Error"
        }

async def scrape_worker(queue, semaphore, browser, pbar):
    """
    Worker task that processes RENs from a queue and updates the progress bar.
    """
    results = []
    async with semaphore:
        page = await browser.new_page()
        base_url = "https://bis.lpeph.gov.my/search?category=negotiator"
        await page.goto(base_url, wait_until="networkidle", timeout=60000)

        while not queue.empty():
            ren_num = await queue.get()
            result = await scrape_ren_data(page, ren_num)
            results.append(result)
            pbar.update(1)
            queue.task_done()
        
        await page.close()
        return results

async def run_efficient_scraper(start_ren, end_ren, num_workers=4):
    """
    Manages the parallel scraping process with a persistent browser and smooth progress bar.
    """
    ren_numbers = list(range(start_ren, end_ren + 1))
    queue = asyncio.Queue()
    for ren in ren_numbers:
        await queue.put(ren)

    semaphore = asyncio.Semaphore(num_workers)
    
    pbar = tqdm(total=len(ren_numbers), desc="Scraping RENs")
    
    try:
        async with async_playwright() as p:
            # ## CHANGE 2: Re-enabled headless mode ##
            browser = await p.chromium.launch(headless=True)
            
            worker_tasks = [
                asyncio.create_task(scrape_worker(queue, semaphore, browser, pbar))
                for _ in range(num_workers)
            ]
            
            all_results = []
            for future in asyncio.as_completed(worker_tasks):
                worker_results = await future
                all_results.extend(worker_results)

            await browser.close()
    finally:
        pbar.close()
    
    if all_results:
        all_results.sort(key=lambda x: x['ID'])
    return all_results


# --- Flask Routes ---
@ren_scraper_bp.route("/")
def index():
    return render_template_string(INDEX_TEMPLATE)

@ren_scraper_bp.route("/scrape", methods=["POST"])
def scrape():
    try:
        start_ren = int(request.form["start_ren"])
        end_ren = int(request.form["end_ren"])

        if start_ren > end_ren:
            return render_template_string(INDEX_TEMPLATE, message="Error: Start REN cannot be greater than End REN.")

        scraped_data = asyncio.run(run_efficient_scraper(start_ren, end_ren))
        
        session['scraped_data'] = scraped_data
        session['start_ren'] = start_ren
        session['end_ren'] = end_ren

        found_count = sum(1 for item in scraped_data if item['scraping_status'] == 'Found')
        message = f"Scraping complete. Found {found_count} of {len(scraped_data)} records."
        if not scraped_data:
            message = "Scraping complete, but no results were found for the given range."

        return render_template_string(RESULTS_TEMPLATE, results=scraped_data, message=message)

    except (ValueError, KeyError):
        return render_template_string(INDEX_TEMPLATE, message="Error: Please provide valid start and end numbers.")

@ren_scraper_bp.route("/download")
def download_excel():
    scraped_data = session.get('scraped_data', None)
    start_ren = session.get('start_ren', 'N/A')
    end_ren = session.get('end_ren', 'N/A')

    if not scraped_data:
        return redirect(url_for('ren_scraper.index'))

    df = pd.DataFrame(scraped_data)
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Negotiators')
    
    output.seek(0)
    
    download_name = f'Negotiators_{start_ren}-{end_ren}.xlsx'

    return send_file(
        output,
        as_attachment=True,
        download_name=download_name,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )