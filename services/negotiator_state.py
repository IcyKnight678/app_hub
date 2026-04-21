import io
import re
import asyncio
import pandas as pd
from tqdm import tqdm
from flask import Blueprint, request, render_template, send_file, flash, redirect, url_for, session, render_template_string
from playwright.async_api import async_playwright, TimeoutError

# Define the new blueprint for this specific service
negotiator_state_bp = Blueprint('negotiator_state', __name__,
                                template_folder='templates',
                                static_folder='static')

# A list of Malaysian states for reliable extraction from an address string
MALAYSIAN_STATES = [
    "JOHOR", "KEDAH", "KELANTAN", "KUALA LUMPUR", "MELAKA", 
    "NEGERI SEMBILAN", "PAHANG", "PERAK", "PERLIS", "PULAU PINANG", 
    "SABAH", "SARAWAK", "SELANGOR", "TERENGGANU", 
    "WILAYAH PERSEKUTUAN LABUAN", "WILAYAH PERSEKUTUAN PUTRAJAYA"
]

def parse_firm_details(firm_string):
    """
    Splits the 'Firm' column string into the firm name and registration number.
    e.g., 'ALLIED GROUP PROPERTY CONSULTANT (SELANGOR) SDN BHD (VE (1) 0189)'
    Returns -> ('ALLIED GROUP PROPERTY CONSULTANT (SELANGOR) SDN BHD', 'VE (1) 0189')
    """
    if not isinstance(firm_string, str):
        return None, None

    firm_string = firm_string.strip()
    if not firm_string.endswith(')'):
        return None, None

    # Find the matching opening parenthesis for the last closing parenthesis
    open_paren_count = 0
    last_open_paren_index = -1
    for i in range(len(firm_string) - 1, -1, -1):
        if firm_string[i] == ')':
            open_paren_count += 1
        elif firm_string[i] == '(':
            open_paren_count -= 1
            if open_paren_count == 0:
                last_open_paren_index = i
                break

    if last_open_paren_index != -1:
        firm_name = firm_string[:last_open_paren_index].strip()
        reg_no = firm_string[last_open_paren_index + 1:-1].strip()
        if firm_name and reg_no:
            return firm_name, reg_no

    return None, None

def extract_state_from_address(address):
    """
    Searches an address string for a Malaysian state name.
    """
    if not isinstance(address, str):
        return "State Not Found"
        
    upper_address = address.upper()
    for state in MALAYSIAN_STATES:
        if re.search(r'\b' + re.escape(state) + r'\b', upper_address):
            return state.title() # Return in a nice format like "Selangor"
            
    return "State Not Found"

async def scrape_firm_address_async(page, firm_name, reg_no):
    """
    Performs the targeted search on the bis.lpeph website for a single firm
    on an existing Playwright page and returns its address.
    """
    try:
        # Fill the form with the specific firm details
        await page.get_by_label("Registration Number").fill(reg_no)
        await page.get_by_label("Firm Name").fill(firm_name)
        
        # Add a small delay to ensure the page is fully interactive
        await page.wait_for_timeout(3000)

        # Click the search button using a more specific locator
        await page.locator('button[type="submit"]:has-text("Search")').click()
        
        # Wait for the result card to appear
        await page.wait_for_selector(".v-list-item__content", timeout=15000)
        
        # Extract the address text
        address_element = page.locator(".v-list-item__content .text-body-1").nth(1)
        
        if await address_element.count() > 0:
            address = await address_element.inner_text()
            return address.strip()
        else:
            return "Address Not Found On Page"
            
    except TimeoutError:
        print(f"Timeout while searching for {firm_name} ({reg_no}).")
        return "Scraping Timed Out"
    except Exception as e:
        print(f"An error occurred while scraping {firm_name}: {e}")
        return "Scraping Error"

async def process_firm_worker(queue, browser, results, pbar):
    """
    Worker task that processes firms from a queue. Each worker uses its own page
    from a shared browser context.
    """
    page = await browser.new_page()
    try:
        while not queue.empty():
            index, firm_string = await queue.get()
            
            try:
                # Navigate to the search page for each firm to ensure a clean state
                await page.goto("https://bis.lpeph.gov.my/search", wait_until="domcontentloaded", timeout=60000)
                
                firm_name, reg_no = parse_firm_details(firm_string)
                
                if firm_name and reg_no:
                    address = await scrape_firm_address_async(page, firm_name, reg_no)
                    state = extract_state_from_address(address)
                    results[index] = state
                else:
                    results[index] = 'Invalid Firm Format'
            
            except Exception as e:
                print(f"Error processing firm {firm_string}: {e}")
                results[index] = 'Worker Error'
            finally:
                queue.task_done()
                pbar.update(1)  # Update the progress bar
    except Exception as e:
        print(f"An error occurred in a worker: {e}")
    finally:
        await page.close()

async def process_all_firms(firm_strings, max_workers=4):
    """
    Manages the asynchronous processing of a list of firm strings using a single
    Playwright browser instance and multiple pages (workers).
    """
    queue = asyncio.Queue()
    # Use a list of the correct size to store results, preserving order
    results = [None] * len(firm_strings)
    
    for i, firm_string in enumerate(firm_strings):
        await queue.put((i, firm_string))

    # Initialize tqdm progress bar
    with tqdm(total=len(firm_strings), desc="Processing Firms") as pbar:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            
            # Create and run worker tasks, passing the progress bar
            worker_tasks = [
                process_firm_worker(queue, browser, results, pbar) for _ in range(max_workers)
            ]
            await asyncio.gather(*worker_tasks)
            
            await browser.close()
            
    return results

RESULTS_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Processing Complete</title>
    <link rel="stylesheet" href="https://stackpath.bootstrapcdn.com/bootstrap/4.5.2/css/bootstrap.min.css">
</head>
<body>
    <div class="container mt-5">
        <div class="card text-center">
            <div class="card-header">
                Success!
            </div>
            <div class="card-body">
                <h5 class="card-title">File Processed Successfully</h5>
                <p class="card-text">Your file has been processed. Click the button below to download the results.</p>
                <a href="{{ url_for('negotiator_state.download_file') }}" class="btn btn-success">Download Processed File</a>
            </div>
        </div>
    </div>
</body>
</html>
"""

@negotiator_state_bp.route('/', methods=['GET', 'POST'])
def upload_and_process_file():
    if request.method == 'POST':
        if 'excel_file' not in request.files or request.files['excel_file'].filename == '':
            flash('No file selected. Please upload an Excel file.', 'danger')
            return redirect(request.url)
        
        file = request.files['excel_file']
        
        if file and file.filename.endswith('.xlsx'):
            try:
                # Ensure 'Phone' column is read as string to prevent scientific notation
                df = pd.read_excel(file, dtype={'Phone': str})
                
                if 'Firm' not in df.columns:
                    flash("The Excel file is missing the required 'Firm' column.", 'danger')
                    return redirect(request.url)
                
                # Remove rows where 'Firm' is N/A or empty
                df.dropna(subset=['Firm'], inplace=True)
                df = df[df['Firm'] != 'N/A'].copy()
                
                firm_strings = df['Firm'].tolist()
                
                # Run the new asynchronous scraper
                states = asyncio.run(process_all_firms(firm_strings, max_workers=4))
                
                # Add the results as the new 'State' column
                df['State'] = states

                # Store the processed DataFrame in the session
                session['processed_data'] = df.to_json(orient='split')

                return render_template_string(RESULTS_TEMPLATE)

            except Exception as e:
                flash(f'An error occurred: {e}', 'danger')
                return redirect(request.url)

    # For GET requests, just show the upload page
    return render_template('negotiator_state/upload_page.html')

@negotiator_state_bp.route('/download')
def download_file():
    processed_data_json = session.get('processed_data', None)

    if not processed_data_json:
        flash('No processed data found to download.', 'warning')
        return redirect(url_for('negotiator_state.upload_and_process_file'))

    try:
        # Convert the JSON string back to a DataFrame
        df = pd.read_json(processed_data_json, orient='split')

        # Prepare the DataFrame for download
        output = io.BytesIO()
        df.to_excel(output, index=False, sheet_name='Processed_Data')
        output.seek(0)
        
        # Clear the session data after preparing the download
        session.pop('processed_data', None)

        return send_file(
            output,
            as_attachment=True,
            download_name='processed_negotiator_data.xlsx',
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
    except Exception as e:
        flash(f'An error occurred during file download: {e}', 'danger')
        return redirect(url_for('negotiator_state.upload_and_process_file'))
