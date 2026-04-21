import io
import time
import pandas as pd
from bs4 import BeautifulSoup, NavigableString
from flask import Flask, render_template, request, Response
from playwright.sync_api import sync_playwright

# Initialize the Flask application
app = Flask(__name__)

def fetch_aop_options():
    """Scrape the available Areas of Practice (AOP) options from the website."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto("https://legaldirectory.malaysianbar.org.my")

            # Click the Law Firm button
            page.wait_for_selector("#searchtypefirm", timeout=10000)
            page.click("#searchtypefirm")

            # Click the dropdown to reveal options
            page.wait_for_selector("button.multiselect.dropdown-toggle", timeout=10000)
            page.click("button.multiselect.dropdown-toggle")

            # Wait for options to load
            page.wait_for_selector("button.multiselect-option", timeout=10000)

            # Extract all options
            aop_options = page.query_selector_all("button.multiselect-option")
            aop_data = [
                {
                    "value": option.query_selector("input").get_attribute("value"),
                    "text": option.inner_text().strip(),
                }
                for option in aop_options
            ]
            browser.close()
        return aop_data
    except Exception as e:
        print(f"Error fetching AOP options: {e}")
        return []

def scrape_lawyer_data(selected_aop_values):
    """Scrape lawyer data and return it as a pandas DataFrame."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_default_timeout(60000)  # 60-second timeout for network actions
            page.goto("https://legaldirectory.malaysianbar.org.my")

            page.wait_for_selector("#searchtypefirm").click()
            page.wait_for_selector("button.multiselect.dropdown-toggle").click()

            for aop_value in selected_aop_values:
                option_checkbox_selector = f"input.form-check-input[value='{aop_value}']"
                page.wait_for_selector(option_checkbox_selector).click()

            page.locator("body").click()
            page.wait_for_selector("#submit").click()
            page.wait_for_selector("#firmpage", state="visible")

            lawyers_data = []
            seen_entries = set()

            total_pages = len(page.query_selector_all("#firmpage option"))
            
            current_page = 1
            while current_page <= total_pages:
                if current_page > 1:
                    page.select_option("#firmpage", str(current_page))
                    time.sleep(2) # Allow page content to update

                soup = BeautifulSoup(page.content(), 'html.parser')
                summary_rows = soup.find_all("div", class_="tblRow")

                for row in summary_rows:
                    name_tag = row.find("span", class_="ftupc ftbold")
                    name = name_tag.text.strip() if name_tag else "N/A"
                    if name == "N/A":
                        continue

                    entry_key = name.lower()
                    if entry_key in seen_entries:
                        continue
                    seen_entries.add(entry_key)

                    location_tag = row.find("div", class_="tblCol2")
                    location_text = location_tag.get_text(separator=" ", strip=True) if location_tag else "N/A"
                    city, state = (location_text.split(',', 1) if ',' in location_text else (location_text, "N/A"))
                    
                    # --- Defensive check for Phone ---
                    phone_tag = row.find("div", class_="stblCol2") # This selector is a bit generic, but it's the first one
                    phone = phone_tag.get_text(separator=" / ", strip=True) if phone_tag else "N/A"
                    
                    # --- ROBUST FIX for Fax (and other optional fields) ---
                    # Set a default value first, then update it only if the data is found.
                    fax = "N/A"
                    fax_label = row.find("span", class_="ft10 ftgrey2", string="Fax:")
                    if fax_label and fax_label.parent:
                        fax_value_tag = fax_label.parent.find_next_sibling("div", class_="stblCol2")
                        if fax_value_tag:
                            fax = fax_value_tag.text.strip()
                            if not fax or fax == '-':
                                fax = "N/A"

                    detail_panel = row.find_next_sibling("div")
                    address = "N/A"
                    aop = "N/A"

                    if detail_panel and detail_panel.has_attr('id') and detail_panel['id'].startswith('fpDetail'):
                        address_label = detail_panel.find("span", class_="ft10 ftgrey1", string="Address:")
                        if address_label and address_label.parent:
                            address_container = address_label.parent.find_next_sibling("div", class_="ctblCol2")
                            if address_container:
                                address = address_container.get_text(separator=" ", strip=True)
                        
                        aop_label = detail_panel.find("span", class_="ft10 ftgrey1", string="Areas of Practice:")
                        if aop_label and aop_label.parent:
                            aop_container = aop_label.parent.find_next_sibling("div", class_="ctblCol2")
                            if aop_container:
                                aop_list = [s for s in aop_container.stripped_strings if s]
                                aop = " | ".join(aop_list) if aop_list else "N/A"

                    lawyers_data.append({
                        "Name": name,
                        "City": city.strip(),
                        "State": state.strip(),
                        "Phone": phone,
                        "Fax": fax,
                        "Address": address,
                        "Areas of Practice": aop,
                    })

                current_page += 1

            browser.close()

        df = pd.DataFrame(lawyers_data)
        return df

    except Exception as e:
        # It's helpful to print the exception to the console for debugging
        import traceback
        print(f"An error occurred during scraping:")
        traceback.print_exc()
        return pd.DataFrame()
    
@app.route('/')
def index():
    """Homepage route: Fetches AOP options and displays them."""
    aop_options = fetch_aop_options()
    return render_template('index.html', aop_options=aop_options)

@app.route('/scrape', methods=['POST'])
def scrape():
    """Scraping route: Gets selected AOPs, scrapes data, and returns an Excel file."""
    selected_aops = request.form.getlist('aop')
    if not selected_aops:
        return "Error: Please select at least one Area of Practice.", 400

    df = scrape_lawyer_data(selected_aops)
    if df.empty:
        return "Error: Could not scrape any data. Please check the console for errors.", 500

    # Create an in-memory Excel file
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Lawyers')
    output.seek(0)

    # Return the file as a download
    return Response(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment;filename=lawyer_data.xlsx"}
    )

if __name__ == '__main__':
    # Make sure to install playwright browsers first by running: playwright install
    app.run(host='0.0.0.0', port=7051)
