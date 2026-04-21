from flask import Blueprint, render_template, request, jsonify, send_from_directory
from bs4 import BeautifulSoup
import base64
import pytesseract
from PIL import Image
import io
from playwright.sync_api import sync_playwright
import pandas as pd
import os
import datetime

kpkt_bp = Blueprint('kpkt', __name__)

# Define the output directory relative to the app's instance folder
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'output', 'kpkt')
if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

def scrape_kpkt(department_id):
    url = f"https://edirektori.kpkt.gov.my/edirektori/index.php/home/grid/{department_id}"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(url, timeout=60000)
            page.wait_for_load_state('networkidle')
            content = page.content()
        except Exception as e:
            print(f"Error fetching the URL with Playwright: {e}")
            return [], None
        finally:
            browser.close()

    soup = BeautifulSoup(content, 'html.parser')
    data = []

    main_panels = soup.find_all('div', class_='panel panel-primary')

    for panel in main_panels:
        main_title_element = panel.find('h4', class_='panel-title')
        main_title = main_title_element.get_text(strip=True) if main_title_element else "No Main Title"
        sub_panels = panel.find_all('div', class_='panel-jabatan')
        if not sub_panels:
            table_body = panel.find('tbody')
            if table_body:
                sub_panels = [panel]
            else:
                continue

        for sub_panel in sub_panels:
            sub_title_element = sub_panel.find('h5', class_='panel-title')
            sub_title = sub_title_element.get_text(strip=True) if sub_title_element else "No Sub Title"
            
            table_body = sub_panel.find('tbody')
            if not table_body:
                continue

            rows = table_body.find_all('tr')
            for row in rows:
                cols = row.find_all('td')
                if len(cols) < 6:
                    continue

                # Image processing for OCR
                img_tag = cols[1].find('img')
                phone_image_text = ""
                if img_tag and 'base64,' in img_tag['src']:
                    base64_string = img_tag['src'].split('base64,')[1]
                    try:
                        img_data = base64.b64decode(base64_string)
                        img = Image.open(io.BytesIO(img_data))
                        phone_image_text = pytesseract.image_to_string(img).strip()
                    except Exception as e:
                        print(f"Error processing image: {e}")
                        phone_image_text = "Error reading image"

                # Extracting text data after handling the image
                name_cell = cols[1]
                if img_tag:
                    img_tag.decompose()
                
                name = name_cell.get_text(separator=' ', strip=True).replace('<strong>', '').replace('</strong>', '')
                position = cols[2].get_text(strip=True)
                grade = cols[3].get_text(strip=True)
                phone = cols[4].get_text(strip=True)
                fax = cols[5].get_text(strip=True)

                data.append({
                    'Main Title': main_title,
                    'Sub Title': sub_title,
                    'Name': name,
                    'Position': position,
                    'Email': phone_image_text,
                    'Grade': grade,
                    'Phone': phone,
                    'Fax': fax
                })

    if data:
        df = pd.DataFrame(data)
        timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"KPKT_Department_{department_id}_{timestamp}.xlsx"
        filepath = os.path.join(OUTPUT_DIR, filename)
        df.to_excel(filepath, index=False)
        return data, filename
    return [], None

@kpkt_bp.route('/')
def index():
    return render_template('kpkt.html')

@kpkt_bp.route('/scrape', methods=['POST'])
def scrape():
    data = request.get_json()
    department_id = data.get('department_id')
    if not department_id:
        return jsonify({'error': 'Department ID is required'}), 400
    
    scraped_data, filename = scrape_kpkt(department_id)
    return jsonify({'data': scraped_data, 'filename': filename})

@kpkt_bp.route('/download/<filename>')
def download_file(filename):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)
