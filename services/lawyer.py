import threading
import pandas as pd
from bs4 import BeautifulSoup, NavigableString
from flask import Blueprint, render_template, request, jsonify, send_file
from playwright.sync_api import sync_playwright
import time
import io
import concurrent.futures
import math

lawyer_bp = Blueprint('lawyer', __name__,
                      template_folder='templates',
                      static_folder='static')

# --- Worker Function for Parallel Scraping ---
def scrape_page_chunk(pages, selected_state, lock, lawyers_data, seen_entries):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        try:
            page.goto("https://legaldirectory.malaysianbar.org.my")

            dropdown_selector = "#state"
            page.wait_for_selector(dropdown_selector, timeout=10000)
            page.select_option(dropdown_selector, value=selected_state)

            search_button_selector = "#submit"
            page.wait_for_selector(search_button_selector, timeout=10000)
            page.click(search_button_selector)

            time.sleep(1)
            page.wait_for_selector("#lawyerpage", state="visible", timeout=20000)

            for current_page in pages:
                page.select_option("#lawyerpage", str(current_page))
                time.sleep(2)

                page_source = page.content()
                soup = BeautifulSoup(page_source, 'html.parser')

                containers = soup.find_all("div", class_="tblRow")
                for container in containers:
                    name = container.find("span", class_="ftupc ftbold").text.strip() if container.find("span", class_="ftupc ftbold") else "N/A"
                    firm = container.find("div", class_="stblCol2").text.strip() if container.find("div", class_="stblCol2") else "N/A"
                    short_address = container.find("div", class_="tblCol2").text.strip() if container.find("div", class_="tblCol2") else "N/A"
                    
                    city, state = "N/A", "N/A"
                    if "," in short_address:
                        parts = [p.strip() for p in short_address.split(',')]
                        if len(parts) > 0:
                            state = parts[-1]
                        if len(parts) > 1:
                            city = parts[-2]
                    
                    address_element = container.find_next(string="Firm:").find_next("span", style="text-transform:uppercase;")
                    address = address_element.text.strip() if address_element else "N/A"

                    phone_element = container.find_next("span", string="Tel:")
                    phone = "N/A"
                    if phone_element:
                        phone_container = phone_element.find_next("div")
                        if phone_container:
                            phone = phone_container.get_text(separator=" | ", strip=True)

                    fax_element = container.find_next("span", string="Fax:")
                    fax = "N/A"
                    if fax_element:
                        fax_container = fax_element.find_next("div")
                        if fax_container:
                            fax = fax_container.get_text(separator=" | ", strip=True)

                    email = container.find_next(string="Email:").find_next("a").text.strip() if container.find_next(string="Email:") else "N/A"

                    if name == "N/A" or address == "N/A":
                        continue

                    entry = name.lower()
                    with lock:
                        if entry not in seen_entries:
                            seen_entries.add(entry)
                            lawyers_data.append({
                                "Name": name,
                                "Firm": firm,
                                "Address": address,
                                "City": city,
                                "State": state,
                                "Phone": phone,
                                "Fax": fax,
                                "Email": email
                            })
        finally:
            page.close()
            context.close()
            browser.close()

# --- Main Scraper Function ---
def scrape_lawyer_data(selected_state):
    try:
        total_pages = 0
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.goto("https://legaldirectory.malaysianbar.org.my")
                page.wait_for_selector("#state", timeout=10000)
                page.select_option("#state", value=selected_state)
                page.wait_for_selector("#submit", timeout=10000)
                page.click("#submit")
                page.wait_for_selector("#lawyerpage", state="visible", timeout=20000)
                dropdown_options = page.query_selector_all("#lawyerpage option")
                total_pages = len(dropdown_options)
            finally:
                page.close()
                browser.close()

        if total_pages == 0:
            return []

        # Prepare for parallel scraping
        lawyers_data = []
        seen_entries = set()
        lock = threading.Lock()
        num_workers = 4
        
        all_pages = list(range(1, total_pages + 1))
        # Distribute pages among workers
        chunk_size = math.ceil(total_pages / num_workers)
        page_chunks = [all_pages[i:i + chunk_size] for i in range(0, total_pages, chunk_size)]

        with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as executor:
            # Submit tasks to the thread pool
            futures = [executor.submit(scrape_page_chunk, chunk, selected_state, lock, lawyers_data, seen_entries) for chunk in page_chunks if chunk]
            
            # Wait for all tasks to complete and handle exceptions
            for future in concurrent.futures.as_completed(futures):
                future.result()  # This will re-raise any exception caught in the worker

        df = pd.DataFrame(lawyers_data).drop_duplicates()
        df = df.sort_values(by='Name').reset_index(drop=True)
        return df.to_dict(orient='records')

    except Exception as e:
        # Log the error for debugging
        print(f"An error occurred: {e}")
        return {"error": str(e)}

# --- Flask Routes ---
@lawyer_bp.route('/')
def index():
    states = [
        "Johore", "Kedah", "Kelantan", "Melaka", "Negeri Sembilan",
        "Pahang", "Perak", "Perlis", "Penang", "Sabah", "Sarawak",
        "Selangor", "Terengganu", "Wilayah Persekutuan Kuala Lumpur",
        "Wilayah Persekutuan Labuan", "Wilayah Persekutuan Putrajaya"
    ]
    return render_template('lawyer/index.html', states=states)

@lawyer_bp.route('/scrape', methods=['POST'])
def scrape():
    state = request.form.get('state')
    if not state:
        return jsonify({"error": "State is required"}), 400
    
    data = scrape_lawyer_data(state)
    return jsonify(data)

@lawyer_bp.route('/download', methods=['POST'])
def download():
    data = request.json.get('data')
    state = request.json.get('state')
    if not data:
        return jsonify({"error": "No data to download"}), 400

    df = pd.DataFrame(data)

    # Reorder columns of the excel file
    column_order = ["Name", "Email", "Firm", "Address", "State", "City", "Phone", "Fax"]
    df = df[column_order]

    output = io.BytesIO()
    writer = pd.ExcelWriter(output, engine='xlsxwriter')
    df.to_excel(writer, index=False, sheet_name='Lawyers')
    writer.close()
    output.seek(0)

    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'Lawyer_{state}.xlsx'
    )
