import io
import pandas as pd
import asyncio
from flask import Flask, request, render_template_string, send_file, session, redirect, url_for
from playwright.async_api import async_playwright
from tqdm import tqdm

# --- 1. Flask Web Application Setup ---

app = Flask(__name__)
# A secret key is required for Flask to manage user sessions.
app.secret_key = 'a-different-secret-key-for-this-version'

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
        <h2>LPEPH Negotiator Scraper (Parallel)</h2>
        <p class="lead">Enter a range of REN numbers to scrape the results. The results will be displayed on the next page.</p>
      </div>

      <div class="row">
        <div class="col-md-12">
          <div class="card p-4">
            <h4 class="mb-3">Scraping Range</h4>
            <form action="/scrape" method="post">
              <div class="row">
                <div class="col-md-6 mb-3">
                  <label for="start_ren" class="form-label">Start REN Number</label>
                  <input type="number" class="form-control" id="start_ren" name="start_ren" placeholder="e.g., 10001" required>
                </div>
                <div class="col-md-6 mb-3">
                  <label for="end_ren" class="form-label">End REN Number</label>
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
          <a href="/" class="btn btn-secondary">&laquo; Back to Scraper</a>
          <a href="/download" class="btn btn-success">Download as Excel</a>
      </div>
      <div class="card">
          <div class="card-body">
              <div class="table-responsive">
                  <table class="table table-striped table-hover">
                      <thead class="table-dark" style="position: sticky; top: 0;">
                          <tr>
                              <th>REN</th>
                              <th>Name</th>
                              <th>Firm</th>
                              <th>Phone</th>
                              <th>Status</th>
                          </tr>
                      </thead>
                      <tbody>
                      {% for item in results %}
                          <tr>
                              <td>{{ item.REN }}</td>
                              <td>{{ item.Name }}</td>
                              <td>{{ item.Firm }}</td>
                              <td>{{ item.Phone }}</td>
                              <td>{{ item.Status }}</td>
                          </tr>
                      {% endfor %}
                      </tbody>
                  </table>
              </div>
          </div>
      </div>
      {% else %}
        <div class="text-center">
            <a href="/" class="btn btn-secondary">&laquo; Back to Scraper</a>
        </div>
      {% endif %}
    </div>
  </body>
</html>
"""

# --- 2. Playwright Scraping Logic (Parallel and Resilient) ---

async def scrape_single_ren(ren_num, semaphore):
    """
    Scrapes data for a single REN number asynchronously.
    Handles missing elements gracefully.
    """
    async with semaphore:
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                page = await browser.new_page()
                
                url = f"https://bis.lpeph.gov.my/search?category=negotiator&registration_no={ren_num}"
                await page.goto(url, wait_until="networkidle", timeout=30000)

                card_locator = page.locator(".v-list-item__content")

                if await card_locator.count() > 0:
                    ren = await card_locator.locator(".text-blue").inner_text()
                    name = await card_locator.locator(".text-high-emphasis").inner_text()
                    
                    # Resiliency Fix: Check if element exists before getting text.
                    firm_locator = card_locator.locator("i.bi-building").locator("xpath=..")
                    firm = (await firm_locator.inner_text()).strip() if await firm_locator.count() > 0 else "N/A"
                    
                    phone_locator = card_locator.locator("i.bi-phone").locator("xpath=..")
                    phone = (await phone_locator.inner_text()).strip() if await phone_locator.count() > 0 else "N/A"
                    
                    status_locator = card_locator.locator("i.bi-calendar-check").locator("xpath=..")
                    status = (await status_locator.inner_text()).strip() if await status_locator.count() > 0 else "N/A"

                    await browser.close()
                    return {
                        "REN": ren,
                        "Name": name,
                        "Firm": firm,
                        "Phone": phone,
                        "Status": status,
                    }
                await browser.close()
                return None
        except Exception:
            # We can ignore errors for single threads and let the progress bar continue.
            return None

async def run_parallel_scraper(start_ren, end_ren, num_processes=8):
    """
    Manages asyncio tasks to scrape multiple REN numbers in parallel.
    """
    results = []
    ren_numbers = list(range(start_ren, end_ren + 1))
    semaphore = asyncio.Semaphore(num_processes)
    
    print(f"Starting async scrape for {len(ren_numbers)} RENs...")
    
    tasks = [scrape_single_ren(ren, semaphore) for ren in ren_numbers]
    
    # tqdm gives a nice progress bar in the terminal
    for future in tqdm(asyncio.as_completed(tasks), total=len(ren_numbers), desc="Scraping RENs"):
        result = await future
        if result:
            results.append(result)

    print(f"Scraping finished. Found {len(results)} records.")
    # Sort results by REN number, as they finish in a random order
    if results:
        results.sort(key=lambda x: int(x['REN'].replace('REN', '')))
    return results

# --- 3. Flask Routes ---

@app.route("/")
def index():
    """Renders the main page."""
    return render_template_string(INDEX_TEMPLATE)

@app.route("/scrape", methods=["POST"])
def scrape():
    """Runs the parallel scraper, stores results, and shows the results page."""
    try:
        start_ren = int(request.form["start_ren"])
        end_ren = int(request.form["end_ren"])

        if start_ren > end_ren:
            return render_template_string(INDEX_TEMPLATE, message="Error: Start REN cannot be greater than End REN.")

        # Run the parallel scraping function with parellel processes
        scraped_data = asyncio.run(run_parallel_scraper(start_ren, end_ren, num_processes=8))
        
        # Store data in session for the download button to use
        session['scraped_data'] = scraped_data
        session['start_ren'] = start_ren
        session['end_ren'] = end_ren

        message = f"Scraping complete. Found {len(scraped_data)} records."
        if not scraped_data:
            message = "Scraping complete, but no results were found for the given range."

        return render_template_string(RESULTS_TEMPLATE, results=scraped_data, message=message)

    except (ValueError, KeyError):
        return render_template_string(INDEX_TEMPLATE, message="Error: Please provide valid start and end numbers.")

@app.route("/download")
def download_excel():
    """Retrieves data from the session and sends it as an Excel file."""
    scraped_data = session.get('scraped_data', None)
    start_ren = session.get('start_ren', 'N/A')
    end_ren = session.get('end_ren', 'N/A')

    if not scraped_data:
        return redirect(url_for('index'))

    df = pd.DataFrame(scraped_data)
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Negotiators')
    
    output.seek(0)
    
    # Create the dynamic filename
    download_name = f'Negotiators {start_ren}-{end_ren}.xlsx'

    return send_file(
        output,
        as_attachment=True,
        download_name=download_name,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

# --- 4. Run the Application ---

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5005, debug=True)
