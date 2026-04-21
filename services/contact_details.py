import asyncio
import pandas as pd
from flask import Blueprint, request, render_template, send_file
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
from bs4 import BeautifulSoup
import re
from urllib.parse import quote_plus
from multiprocessing import Pool
import os

contact_details_bp = Blueprint('contact_details', __name__,
                               template_folder='templates',
                               static_folder='static')

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

async def get_contact_details(firm_name):
    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        page.set_default_timeout(10000)

        phone_numbers = set()
        emails = set()

        try:
            encoded_firm_name = quote_plus(firm_name)
            await page.goto(f"https://duckduckgo.com/?q={encoded_firm_name} website")

            first_link = await page.query_selector('article[data-testid="result"] h2 a')
            if first_link:
                await first_link.click()
                await page.wait_for_load_state('networkidle')
                
                soup = BeautifulSoup(await page.content(), 'lxml')
                
                phone_regex = re.compile(r'[\d\s\-\(\)+]{8,}')
                email_regex = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
                
                def find_details(soup_obj):
                    for text in soup_obj.stripped_strings:
                        phone_matches = phone_regex.findall(text)
                        for match in phone_matches:
                            sanitized_number = re.sub(r'[\s\-\(\)\+]', '', match)
                            if 8 <= len(sanitized_number) <= 15 and (sanitized_number.startswith('0') or sanitized_number.startswith('6')):
                                phone_numbers.add(sanitized_number)
                        
                        email_matches = email_regex.findall(text)
                        for email in email_matches:
                            emails.add(email)

                find_details(soup)

                if len(phone_numbers) < 3 or len(emails) < 3:
                    contact_links = soup.find_all('a', href=re.compile(r'contact|hubungi', re.IGNORECASE))
                    for link in contact_links:
                        try:
                            contact_url = link['href']
                            if not contact_url.startswith('http'):
                                from urllib.parse import urljoin
                                contact_url = urljoin(page.url, contact_url)
                            
                            await page.goto(contact_url)
                            await page.wait_for_load_state('networkidle')
                            find_details(BeautifulSoup(await page.content(), 'lxml'))
                        except Exception as e:
                            pass

                return list(phone_numbers)[:3], list(emails)[:3]
            else:
                return [], []
        except Exception as e:
            return list(phone_numbers)[:3], list(emails)[:3]
        finally:
            await browser.close()

def scrape_firm(firm_name):
    print(f"Scraping contact details for: {firm_name}")
    numbers, emails = asyncio.run(get_contact_details(firm_name))
    print(f"Found Numbers: {numbers}, Found Emails: {emails}")
    return {'numbers': numbers, 'emails': emails}

def process_file(file_path):
    df = pd.read_excel(file_path)
    
    if "Name" not in df.columns:
        print("Error: 'Name' column not found in the Excel file.")
        return

    firm_names = df["Name"].tolist()
    
    with Pool(4) as p:
        results = p.map(scrape_firm, firm_names)

    for i in range(3):
        col_name = f"Contact_{i+1}"
        df[col_name] = [res['numbers'][i] if i < len(res['numbers']) else None for res in results]

    for i in range(3):
        col_name = f"Email_{i+1}"
        df[col_name] = [res['emails'][i] if i < len(res['emails']) else None for res in results]

    df.to_excel(file_path, index=False)
    print(f"Successfully updated {file_path}")

@contact_details_bp.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        if 'file' not in request.files:
            return 'No file part'
        file = request.files['file']
        if file.filename == '':
            return 'No selected file'
        if file and file.filename.endswith('.xlsx'):
            filepath = os.path.join(UPLOAD_FOLDER, file.filename)
            file.save(filepath)
            
            process_file(filepath)
            
            return send_file(filepath, as_attachment=True)
    return render_template('contact_details/index.html')
