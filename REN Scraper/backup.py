import asyncio
from flask import Flask, request, render_template, send_from_directory
from playwright.async_api import async_playwright
import openpyxl
import os
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
import time

app = Flask(__name__)

# --- Configuration ---
BASE_URL = "https://bis.lpeph.gov.my/search"
OUTPUT_FOLDER = 'output'
app.config['OUTPUT_FOLDER'] = OUTPUT_FOLDER

# --- Ensure directories exist ---
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# --- Playwright Scraping Logic ---
async def search_negotiator(page, ren_number_str):
    """
    Searches for a negotiator by their REN number and extracts detailed information.
    """
    print(f"--- Starting Search for REN: {ren_number_str} ---")
    try:
        # Step 1: Click the "Search for Negotiator" accordion
        await page.locator('button:has-text("Search for Negotiator")').click()
        await page.wait_for_timeout(500)

        # Step 2: Fill in the REN number
        await page.locator('#inputRegNo').fill(ren_number_str)
        await page.wait_for_timeout(500)

        # Step 3: Click the search button and wait for results to load
        await page.locator('button[type="submit"]:has-text("Search")').click()
        await page.wait_for_timeout(1000)

        # Step 4: Wait for and parse the result
        print(f"Status: Waiting for result for REN {ren_number_str}...")
        result_item = page.locator("div.v-list-item").first
        await result_item.wait_for(timeout=10000) # Increased timeout for stability
        print(f"Status: Result item found for {ren_number_str}.")

        # --- Extract all required details ---
        ren_found = await result_item.locator("div.text-h6.text-blue").inner_text()
        name = await result_item.locator("div.text-h6.text-black").inner_text()
        
        try:
            agency = await result_item.locator("div.text-body-1.text-teal").inner_text()
        except Exception:
            agency = "Not Found" # Default value if agency is not listed

        try:
            phone = await result_item.locator("div.text-body-1:has(i.bi-phone)").inner_text()
        except Exception:
            phone = "Not Found"
            
        status = await result_item.locator("div.text-body-1.uppercase").inner_text()

        print(f"Success: Found REN: {ren_found.strip()}, Name: {name.strip()}")
        return (ren_found.strip(), name.strip(), agency.strip(), phone.strip(), status.strip())

    except Exception as e:
        print(f"Error: No results found or a timeout occurred for REN {ren_number_str}.")
        return ("Not Found", "Not Found", "Not Found", "Not Found", "Not Found")

# --- Worker Setup ---
def worker(ren_number_str):
    """Synchronous wrapper for the async scraper."""
    return asyncio.run(run_scraper(ren_number_str))

async def run_scraper(ren_number_str):
    """Main async scraping logic for one REN number."""
    print(f"--- Processing REN: {ren_number_str} ---")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(BASE_URL, wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
            scraped_data = await search_negotiator(page, ren_number_str)
            
            print(f"--- Finished processing for {ren_number_str} ---")
            return (ren_number_str,) + scraped_data
        except Exception as e:
            print(f"A critical error occurred in the main scraper for {ren_number_str}: {e}")
            return (ren_number_str, "Critical Error", "Critical Error", "Critical Error", "Critical Error", "Critical Error")
        finally:
            await browser.close()

# --- Flask Routes ---
@app.route('/')
def index():
    """Serves the main HTML page with the range input form."""
    return render_template('index.html')

@app.route('/process', methods=['POST'])
def process():
    """
    Handles the range input and starts the scraping process.
    This function now ensures results are written in ascending order.
    """
    try:
        start_ren = int(request.form['start_ren'])
        end_ren = int(request.form['end_ren'])
        if start_ren > end_ren:
            return "Start REN cannot be greater than End REN.", 400
    except (ValueError, KeyError):
        return "Invalid range provided.", 400

    tasks = [f"{i:05d}" for i in range(start_ren, end_ren + 1)]

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Negotiator Data"
    header = ["REN Searched", "REN Found", "Name", "Agency", "Phone Number", "Status"]
    sheet.append(header)

    # --- IMPROVEMENT: Collect all results before writing ---
    all_results = []
    with ProcessPoolExecutor(max_workers=4) as executor:
        future_to_ren = {executor.submit(worker, ren_str): ren_str for ren_str in tasks}

        for future in as_completed(future_to_ren):
            ren_searched = future_to_ren[future]
            try:
                # Store the result in a list as it completes
                result_data = future.result()
                all_results.append(result_data)
                print(f"Info: Completed processing for {ren_searched}.")
            except Exception as e:
                print(f"An exception occurred processing the result for {ren_searched}: {e}")
                # Store error information to maintain order and context
                all_results.append((ren_searched, "Processing Error", str(e), "", "", ""))

    # --- IMPROVEMENT: Sort results by the 'REN Searched' number ---
    all_results.sort(key=lambda x: x[0])

    # --- IMPROVEMENT: Write sorted results to the sheet ---
    for result_data in all_results:
        # Only write rows where data was successfully found
        if result_data[1] not in ["Not Found", "Processing Error", "Critical Error"]:
            sheet.append(result_data)
            print(f"Excel Action: Wrote sorted results for {result_data[0]} to the sheet.")
        else:
            # Optionally, you could write errors to the sheet here if desired
            # sheet.append(result_data) 
            print(f"Info: Skipping write for {result_data[0]} as no data was found or an error occurred.")

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    output_filename = f"Negotiator_Data_{start_ren}_to_{end_ren}_{timestamp}.xlsx"
    output_path = os.path.join(app.config['OUTPUT_FOLDER'], output_filename)
    workbook.save(output_path)

    return send_from_directory(app.config['OUTPUT_FOLDER'], output_filename, as_attachment=True)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5005, debug=True, threaded=False)