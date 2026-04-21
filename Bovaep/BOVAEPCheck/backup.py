import asyncio
from flask import Flask, request, render_template, send_from_directory
from playwright.async_api import async_playwright
import openpyxl
import os
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed

app = Flask(__name__)

# --- Configuration ---
BASE_URL = "https://bis.lpeph.gov.my/search"
UPLOAD_FOLDER = 'uploads'
OUTPUT_FOLDER = 'output'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['OUTPUT_FOLDER'] = OUTPUT_FOLDER

# --- Ensure directories exist ---
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# --- Playwright Scraping Logic ---

async def search_member(page, reg_no):
    """Searches for a member using the finalized workflow."""
    print("--- Starting Search for Member ---")
    await page.locator('button:has-text("Search for Member")').click()
    print("Action: Clicked 'Search for Member' accordion.")
    await page.wait_for_timeout(1000) # Timeout reduced

    await page.locator("#inputRegNo").fill(str(reg_no))
    print(f"Action: Entered '{reg_no}' into #inputRegNo.")
    await page.wait_for_timeout(1000) # Timeout reduced

    await page.locator('button[type="submit"]:has-text("Search")').click()
    print("Action: Clicked the final 'Search' button.")
    
    try:
        print("Status: Waiting for member result to appear...")
        result_item = page.locator("div.v-list-item").first
        await result_item.wait_for(timeout=15000)
        print("Status: Member result item found.")
        await page.wait_for_timeout(1000) # Timeout reduced

        name_element = result_item.locator("div.text-h6")
        name = await name_element.inner_text()
        
        details_element = result_item.locator("div.text-h6 + div")
        details_line = await details_element.inner_text()
        
        all_reg_numbers = details_line.split('-')[-1].strip()
        
        print(f"Success: Found Name: {name.strip()}, Reg Numbers: {all_reg_numbers}")
        return name.strip(), all_reg_numbers
        
    except Exception as e:
        print(f"Error: No member results found or a timeout occurred for {reg_no}. Details: {e}")
        return "Not Found", "Not Found"

async def search_negotiator(page, ic_number):
    """Searches for a negotiator and parses the correct result structure."""
    print("--- Starting Search for Negotiator ---")

    # Steps 1, 2, and 3 are finalized
    await page.locator('button:has-text("Search for Negotiator")').click()
    print("Action: Clicked 'Search for Negotiator' accordion.")
    await page.wait_for_timeout(1000) # Timeout reduced

    ic_number_div = page.locator("div.col-md-12:has(label:has-text('IC Number'))")
    await ic_number_div.locator('input[type="text"]').fill(str(ic_number))
    print(f"Action: Entered IC Number '{ic_number}' into the correct input field.")
    await page.wait_for_timeout(1000) # Timeout reduced

    await page.locator('button[type="submit"]:has-text("Search")').click()
    print("Action: Clicked the final 'Search' button.")

    try:
        # Step 4: Parse the specific negotiator result structure.
        print("Status: Waiting for negotiator result to appear...")
        result_item = page.locator("div.v-list-item").first
        await result_item.wait_for(timeout=15000)
        print("Status: Negotiator result item found.")
        await page.wait_for_timeout(1000) # Timeout reduced

        # **THE FIX:** Use the correct selectors for the negotiator result.
        ren_element = result_item.locator("div.text-h6.text-blue")
        ren_no = await ren_element.inner_text()
        print(f"Extracted REN: '{ren_no.strip()}'")

        name_element = result_item.locator("div.text-h6.text-black")
        name = await name_element.inner_text()
        # Clean up the name in case there's extra text like '()'
        clean_name = name.split('(')[0].strip()
        print(f"Extracted Name: '{clean_name}'")

        # Return the Name and the REN number.
        return clean_name, ren_no.strip()

    except Exception as e:
        print(f"Error: No negotiator results found or a timeout occurred for {ic_number}. Details: {e}")
        return "Not Found", "Not Found"

# --- Worker setup ---
def worker(reg_no, search_type):
    """Synchronous wrapper for the async scraper."""
    return asyncio.run(run_scraper(reg_no, search_type))

async def run_scraper(reg_no, search_type):
    """Main async scraping logic for one item."""
    print(f"--- Processing ID: {reg_no}, Type: {search_type} ---")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True) # Headless enabled
        page = await browser.new_page()
        try:
            await page.goto(BASE_URL, wait_until="domcontentloaded")
            await page.wait_for_timeout(1000) # Timeout reduced

            if search_type == 'member':
                name, new_reg = await search_member(page, str(reg_no))
            else: # negotiator
                name, new_reg = await search_negotiator(page, str(reg_no))

            print(f"--- Finished processing for {reg_no} ---")
            return reg_no, name, new_reg
        except Exception as e:
            print(f"A critical error occurred in the main scraper for {reg_no}: {e}")
            return reg_no, "Critical Error", "Critical Error"
        finally:
            await browser.close()

def process_file(filepath, search_type, original_filename):
    """Processes the Excel file using the scraper."""
    if search_type == 'member':
        reg_no_col, name_col, new_reg_col = 2, 5, 6
    else: # negotiator
        reg_no_col, name_col, new_reg_col = 1, 4, 5

    workbook = openpyxl.load_workbook(filepath)
    sheet = workbook.active

    tasks = []
    reg_to_row = {}
    for row in range(2, sheet.max_row + 1):
        reg_no_cell = sheet.cell(row=row, column=reg_no_col)
        reg_no = reg_no_cell.value
        if reg_no:
            if reg_no not in reg_to_row:
                tasks.append(reg_no)
                reg_to_row[reg_no] = []
            reg_to_row[reg_no].append(row)

    with ProcessPoolExecutor(max_workers=4) as executor: # Parallel processes set to 4
        future_to_reg = {executor.submit(worker, reg_no, search_type): reg_no for reg_no in tasks}

        for future in as_completed(future_to_reg):
            original_reg_no = future_to_reg[future]
            try:
                _processed_reg_no, name, new_reg = future.result()
                for row_num in reg_to_row[original_reg_no]:
                    sheet.cell(row=row_num, column=name_col).value = name
                    sheet.cell(row=row_num, column=new_reg_col).value = new_reg
                print(f"Excel Action: Wrote results for {original_reg_no} to the sheet.")
            except Exception as e:
                print(f"An exception occurred writing results for {original_reg_no}: {e}")
                for row_num in reg_to_row[original_reg_no]:
                    sheet.cell(row=row_num, column=name_col).value = "Write Error"
                    sheet.cell(row=row_num, column=new_reg_col).value = "Write Error"

    output_filename = f"Updated_{original_filename}"
    output_path = os.path.join(app.config['OUTPUT_FOLDER'], output_filename)
    workbook.save(output_path)
    return output_filename

# --- Flask Routes ---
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

    return "Invalid file type", 400

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)