import asyncio
from flask import Flask, request, render_template, send_from_directory
from playwright.async_api import async_playwright
import openpyxl
import os
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed

app = Flask(__name__)

# --- Configuration ---
UPLOAD_FOLDER = 'uploads'
OUTPUT_FOLDER = 'output'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['OUTPUT_FOLDER'] = OUTPUT_FOLDER

# --- Ensure directories exist ---
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# --- Playwright Scraping Logic (Combined & Corrected) ---

async def scrape_data(page, search_id, search_type):
    """
    Scrapes data for a single ID by constructing a direct URL.
    This function handles both 'member' and 'negotiator' types with corrected selectors.
    """
    if search_type == 'member':
        url = f"https://bis.lpeph.gov.my/search?category=member&registration_no={search_id}"
        print(f"Action: Navigating to Member URL for ID: {search_id}")
    else: # negotiator
        url = f"https://bis.lpeph.gov.my/search?category=negotiator&nric_no={search_id}"
        print(f"Action: Navigating to Negotiator URL for ID: {search_id}")

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        # A small wait can help ensure all dynamic elements are rendered.
        await page.wait_for_timeout(1500)

        result_item = page.locator("div.v-list-item").first
        await result_item.wait_for(timeout=15000)
        print(f"Status: Result found for ID: {search_id}")

        if search_type == 'member':
            # Extract data for Member (This logic remains the same)
            name_element = result_item.locator("div.text-h6")
            name = await name_element.inner_text()
            
            details_element = result_item.locator("div.text-h6 + div")
            details_line = await details_element.inner_text()
            
            all_reg_numbers = details_line.split('-')[-1].strip()
            
            print(f"Success: Found Name: {name.strip()}, Reg Numbers: {all_reg_numbers}")
            return name.strip(), all_reg_numbers

        else: # negotiator
            # --- THE FIX: Use the correct selectors for Negotiator ---
            # The REN is in a <span> with class 'text-blue'
            ren_element = result_item.locator("span.text-blue")
            ren_no = await ren_element.inner_text()
            
            # The Name is in a <span> with class 'text-high-emphasis'
            name_element = result_item.locator("span.text-high-emphasis")
            name = await name_element.inner_text()
            
            # Clean up the name in case there's extra text like '()'
            clean_name = name.split('(')[0].strip()
            
            print(f"Success: Found Name: '{clean_name}', REN: '{ren_no.strip()}'")
            return clean_name, ren_no.strip()

    except Exception as e:
        print(f"Error: No results found or timeout for {search_id}. Details: {e}")
        return "Not Found", "Not Found"

# --- Worker setup (No changes needed here) ---
def worker(search_id, search_type):
    """Synchronous wrapper for the async scraper."""
    return asyncio.run(run_scraper(search_id, search_type))

async def run_scraper(search_id, search_type):
    """Main async scraping logic for one item using the direct URL method."""
    print(f"--- Processing ID: {search_id}, Type: {search_type} ---")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            name, new_reg = await scrape_data(page, str(search_id), search_type)
            print(f"--- Finished processing for {search_id} ---")
            return search_id, name, new_reg
        except Exception as e:
            print(f"A critical error occurred in the main scraper for {search_id}: {e}")
            return search_id, "Critical Error", "Critical Error"
        finally:
            await browser.close()

# --- File Processing (No changes needed here) ---
def process_file(filepath, search_type, original_filename):
    """Processes the Excel file using the scraper."""
    if search_type == 'member':
        id_col, name_col, new_reg_col = 2, 5, 6
    else: # negotiator
        id_col, name_col, new_reg_col = 1, 4, 5

    workbook = openpyxl.load_workbook(filepath)
    sheet = workbook.active

    tasks = []
    id_to_row = {}
    for row in range(2, sheet.max_row + 1):
        cell_value = sheet.cell(row=row, column=id_col).value
        if cell_value:
            search_id = str(cell_value).strip()
            if search_id not in id_to_row:
                tasks.append(search_id)
                id_to_row[search_id] = []
            id_to_row[search_id].append(row)

    with ProcessPoolExecutor(max_workers=4) as executor:
        future_to_id = {executor.submit(worker, search_id, search_type): search_id for search_id in tasks}

        for future in as_completed(future_to_id):
            original_id = future_to_id[future]
            try:
                _processed_id, name, new_reg = future.result()
                for row_num in id_to_row[original_id]:
                    sheet.cell(row=row_num, column=name_col).value = name
                    sheet.cell(row=row_num, column=new_reg_col).value = new_reg
                print(f"Excel Action: Wrote results for {original_id} to the sheet.")
            except Exception as e:
                print(f"An exception occurred writing results for {original_id}: {e}")
                for row_num in id_to_row[original_id]:
                    sheet.cell(row=row_num, column=name_col).value = "Write Error"
                    sheet.cell(row=row_num, column=new_reg_col).value = "Write Error"

    output_filename = f"Updated_{original_filename}"
    output_path = os.path.join(app.config['OUTPUT_FOLDER'], output_filename)
    workbook.save(output_path)
    return output_filename

# --- Flask Routes (No changes needed here) ---
@app.route('/')
def index():
    """Serves the main HTML page."""
    return render_template('index.html')

@app.route('/process', methods=['POST'])
def process():
    """Handles file upload and starts the scraping process."""
    if 'excel_file' not in request.files:
        return "No file part", 400
    file = request.files['excel_file']
    if file.filename == '':
        return "No selected file", 400
    
    if file and file.filename.endswith('.xlsx'):
        filename = f"{uuid.uuid4()}.xlsx"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        search_type = request.form.get('search_type')
        
        output_filename = process_file(filepath, search_type, file.filename)
        
        os.remove(filepath)
        
        return send_from_directory(app.config['OUTPUT_FOLDER'], output_filename, as_attachment=True)

    return "Invalid file type. Please upload a .xlsx file.", 400

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)