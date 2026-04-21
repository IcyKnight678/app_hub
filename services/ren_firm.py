import io
import pandas as pd
from flask import Blueprint, request, render_template, send_file, session, redirect, url_for
from playwright.sync_api import sync_playwright
import openpyxl

ren_firm_bp = Blueprint('ren_firm', __name__,
                        template_folder='templates',
                        static_folder='static')

states = {
    "Johor": 9,
    "Kedah": 7,
    "Kelantan": 8,
    "Kuala Lumpur": 13,
    "Melaka": 5,
    "Negeri Sembilan": 6,
    "Pahang": 10,
    "Perak": 1,
    "Perlis": 12,
    "Pulau Pinang": 4,
    "Sabah": 2,
    "Sarawak": 3,
    "Selangor": 14,
    "Terengganu": 11,
    "Wilayah Persekutuan Labuan": 16,
    "Wilayah Persekutuan Putrajaya": 15
}

def scrape_firms(state_id):
    results = []
    scraped_firm_ids = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        base_url = f"https://bis.lpeph.gov.my/search?category=firm&state_id={state_id}"
        page.goto(base_url, wait_until="networkidle", timeout=60000)

        while True:
            previous_scraped_count = len(scraped_firm_ids)
            cards = page.locator(".v-list-item__content").all()

            if not cards:
                break

            for card in cards:
                name = card.locator(".text-h6.text-blue").inner_text()
                reg_no = card.locator(".text-body-1.text-green").inner_text()
                address_element = card.locator(".text-body-1 >> nth=1")
                address = (address_element.inner_text()).strip() if address_element.count() > 0 else "N/A"
                
                firm_id = (name, reg_no)
                if firm_id not in scraped_firm_ids:
                    results.append({
                        "Name": name,
                        "Registration No": reg_no,
                        "Address": address
                    })
                    scraped_firm_ids.add(firm_id)

            if len(scraped_firm_ids) == previous_scraped_count:
                break

            next_button = page.locator('a:has-text("Next »")')
            if next_button.count() > 0:
                next_button.click()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(2000)  # Wait for 3 seconds for the page to load
            else:
                break
                
        browser.close()
    return results

@ren_firm_bp.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        state_name = request.form["state"]
        state_id = states[state_name]
        
        scraped_data = scrape_firms(state_id)
        session['scraped_data'] = scraped_data
        session['selected_state'] = state_name
        
        return redirect(url_for('ren_firm.index', page=1))

    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    scraped_data = session.get('scraped_data', [])
    selected_state = session.get('selected_state', None)

    if not scraped_data:
        return render_template('ren_firm/index.html', states=states)

    total_items = len(scraped_data)
    total_pages = (total_items + per_page - 1) // per_page
    start = (page - 1) * per_page
    end = start + per_page
    paginated_data = scraped_data[start:end]

    return render_template('ren_firm/index.html', 
                           states=states, 
                           results=paginated_data, 
                           selected_state=selected_state,
                           page=page,
                           total_pages=total_pages)

@ren_firm_bp.route("/download")
def download_excel():
    scraped_data = session.get('scraped_data', None)
    if not scraped_data:
        return redirect(url_for('ren_firm.index'))

    df = pd.DataFrame(scraped_data)
    df = df[['Name', 'Registration No', 'Address']]
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Firms')
    
    output.seek(0)
    
    return send_file(
        output,
        as_attachment=True,
        download_name='firm_data.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
