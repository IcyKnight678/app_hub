from flask import Blueprint, render_template, request, send_file, jsonify
import datetime
from bs4 import BeautifulSoup
import pandas as pd
import os
import re
from urllib.parse import quote_plus
import asyncio
import logging
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
import google.generativeai as genai
from dotenv import load_dotenv
from concurrent.futures import ProcessPoolExecutor # <-- Import ProcessPoolExecutor

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

load_dotenv()

gemini_api_key = os.getenv("GEMINI_API_KEY")

# --- SOLUTION 3: RUN GEMINI IN A SEPARATE PROCESS ---
# This function MUST be at the top level of the module so it can be "pickled"
# and sent to the worker process.
def run_gemini_in_process(company_name, company_website, api_key):
    """
    A simple, synchronous function designed to be run in a separate process.
    It initializes the Gemini client, makes one call, and returns the result.
    """
    if not company_website:
        return "Category not identifiable"
    if not api_key:
        return "Category not identifiable"
    
    try:
        # Each process must configure its own instance
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        prompt = f"Based on the website {company_website}, what is the primary business category of the company '{company_name}'? Respond with only the category name (e.g., Mining & Minerals, Technology, Real Estate)."
        
        # Use the synchronous generate_content method
        response = model.generate_content(prompt)
        
        return response.text.strip()
    except Exception as e:
        # Log the error from within the process if possible, or just return an error string
        print(f"Error in Gemini subprocess for {company_name}: {e}")
        return "Category not identifiable"

# --------------------------------------------------------

bursa_bp = Blueprint('bursa', __name__, template_folder='templates')

async def get_linkedin_profiles(company_name, num_profiles, query):
    # This function remains unchanged
    profiles = []
    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            search_query = f'{company_name} linkedin {query}'
            logging.info(f"Searching LinkedIn for {company_name} with query on DuckDuckGo: {search_query}")
            await page.goto(f"https://duckduckgo.com/?q={quote_plus(search_query)}", timeout=60000)

            await page.wait_for_load_state('networkidle')
            await page.wait_for_timeout(10000)

            links = await page.query_selector_all('article[data-testid="result"] h2 a')
            if not links:
                logging.warning(f"No DuckDuckGo search results found for LinkedIn profiles for {company_name}.")

            for link in links:
                href = await link.get_attribute('href')
                if href and 'linkedin.com/in/' in href:
                    title = await link.inner_text()
                    name = title.split(' - ')[0]
                    logging.info(f"Found profile for {company_name}: {name} - {href}")
                    profiles.append({'name': name, 'link': href})
                    if len(profiles) >= num_profiles:
                        break
        except Exception as e:
            logging.error(f"Error scraping LinkedIn profiles for {company_name}: {e}")
            screenshot_path = f"linkedin_error_{company_name.replace(' ', '_')}.png"
            await page.screenshot(path=screenshot_path)
            logging.info(f"A screenshot of the error page has been saved to: {screenshot_path}")
        finally:
            await browser.close()
    return profiles

async def get_contact_details_parallel(company_name):
    # This function remains unchanged
    emails = set()
    phone_numbers = set()
    addresses = set()
    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        page.set_default_timeout(20000)
        try:
            encoded_firm_name = quote_plus(f'"{company_name}" website')
            await page.goto(f"https://duckduckgo.com/?q={encoded_firm_name}")
            links = await page.query_selector_all('article[data-testid="result"] h2 a')
            if links:
                first_link_href = await links[0].get_attribute('href')
                if first_link_href and 'bursamalaysia.com' in first_link_href and len(links) > 1:
                    await links[1].click()
                else:
                    await links[0].click()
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
                    if not addresses:
                        text_content = soup_obj.get_text()
                        address_keywords = ['street', 'road', 'jalan', 'lorong', 'taman', 'building', 'tower']
                        sentences = re.split(r'[.\n]', text_content)
                        for sentence in sentences:
                            if any(keyword in sentence.lower() for keyword in address_keywords):
                                clean_address = ' '.join(sentence.strip().split())
                                if len(clean_address) > 15:
                                    addresses.add(clean_address)
                                    break
                find_details(soup)
                if len(phone_numbers) < 3 or len(emails) < 3:
                    contact_links = soup.find_all('a', href=re.compile(r'contact|hubungi', re.IGNORECASE))
                    for link in contact_links[:2]:
                        try:
                            from urllib.parse import urljoin
                            contact_url = link['href']
                            if not contact_url.startswith('http'):
                                contact_url = urljoin(page.url, contact_url)
                            await page.goto(contact_url)
                            await page.wait_for_load_state('networkidle')
                            find_details(BeautifulSoup(await page.content(), 'lxml'))
                        except Exception as e:
                            logging.error(f"Could not follow contact link for {company_name}: {e}")
            else:
                logging.warning(f"No search results found for {company_name}.")
        except Exception as e:
            logging.error(f"Error getting contact details for {company_name}: {e}")
        finally:
            await browser.close()
    return list(emails)[:3], list(phone_numbers)[:3], list(addresses)[:1]

# --- MODIFIED to accept the executor ---
async def process_company_async(company, num_profiles, linkedin_query, executor):
    """Asynchronously gathers all details for a single company."""
    logging.info(f"Asynchronously scraping details for: {company['Company Name']}")

    # Get the current running event loop to schedule the process task
    loop = asyncio.get_running_loop()

    details_task = get_contact_details_parallel(company['Company Name'])
    linkedin_task = get_linkedin_profiles(company['Company Name'], num_profiles, linkedin_query)
    
    # --- CHANGE ---
    # Schedule the synchronous Gemini function to run in the process pool executor.
    # This does NOT block the main thread. It returns a future that asyncio can await.
    logging.info(f"Scheduling Gemini task in separate process for: {company['Company Name']}")
    category_task = loop.run_in_executor(
        executor, 
        run_gemini_in_process, 
        company['Company Name'], 
        company['Company Website'],
        gemini_api_key  # Pass the API key to the new process
    )
    # --- END CHANGE ---

    (emails, phones, addresses), linkedin_profiles, category = await asyncio.gather(
        details_task,
        linkedin_task,
        category_task
    )
    
    logging.info(f"Received category from subprocess for {company['Company Name']}: {category}")

    company.update({
        'Email 1': emails[0] if emails else '', 'Email 2': emails[1] if len(emails) > 1 else '', 'Email 3': emails[2] if len(emails) > 2 else '',
        'Contact Number 1': phones[0] if phones else '', 'Contact Number 2': phones[1] if len(phones) > 1 else '', 'Contact Number 3': phones[2] if len(phones) > 2 else '',
        'Address': addresses[0] if addresses else '',
        'Category': category
    })

    for i in range(num_profiles):
        if i < len(linkedin_profiles):
            company[f'HR Name {i+1}'] = linkedin_profiles[i]['name']
            company[f'LinkedIn Profile {i+1}'] = linkedin_profiles[i]['link']
        else:
            company[f'HR Name {i+1}'] = ''
            company[f'LinkedIn Profile {i+1}'] = ''

    return company

# --- MODIFIED to create and manage the ProcessPoolExecutor ---
async def scrape_bursa_data(market_url, range_start_str, range_end_str, num_profiles, linkedin_query):
    """Scrapes company data from Bursa Malaysia and processes details concurrently using asyncio."""
    # ... (The initial part of scraping the company list is exactly the same)
    companies = []
    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            logging.info(f"Navigating to market URL: {market_url}")
            await page.goto(market_url, timeout=20000, wait_until='networkidle')
            unique_companies = set()
            await page.wait_for_selector('#DataTables_Table_0_paginate', timeout=10000)
            logging.info("DataTable has initialized.")
            while True:
                rows = await page.locator('table.listed-company-table tbody tr').all()
                if not rows: break
                for row in rows:
                    cols = await row.locator('td').all()
                    if len(cols) > 2:
                        company_name_text = await cols[1].inner_text()
                        company_name = company_name_text.split(' [')[0].strip() if ' [' in company_name_text else company_name_text.strip()
                        website_locator = cols[2].locator('a')
                        company_website = await website_locator.get_attribute('href') if await website_locator.count() > 0 else ''
                        unique_companies.add((company_name, company_website))
                page_info = await page.evaluate('''() => $('table.listed-company-table').DataTable().page.info()''')
                if page_info['page'] + 1 >= page_info['pages']: break
                await page.evaluate('''() => $('table.listed-company-table').DataTable().page('next').draw('page')''')
                await page.wait_for_timeout(2000)
            companies = sorted([{'Company Name': name, 'Company Website': web} for name, web in unique_companies], key=lambda x: x['Company Name'])
            start = int(range_start_str) - 1 if range_start_str and range_start_str.isdigit() else None
            end = int(range_end_str) if range_end_str and range_end_str.isdigit() else None
            if start is not None or end is not None: companies = companies[start:end]
        except Exception as e:
            logging.error(f"An error occurred during scraping company list: {e}")
        finally:
            await context.close()
            await browser.close()

    if companies:
        total_companies = len(companies)
        logging.info(f"Finished scraping company list. Total {total_companies}. Processing details...")
        
        # --- CHANGE ---
        # Create the ProcessPoolExecutor here. The `with` statement ensures it's properly closed.
        with ProcessPoolExecutor() as executor:
            semaphore = asyncio.Semaphore(4)

            # The helper now needs to accept and pass the executor
            async def process_with_semaphore(company, exec_instance):
                async with semaphore:
                    return await process_company_async(company, num_profiles, linkedin_query, exec_instance)

            # Pass the executor instance to each task
            tasks = [process_with_semaphore(c, executor) for c in companies]
            
            all_company_data = await asyncio.gather(*tasks)
            return all_company_data
        # --- END CHANGE ---
        
    return []

# --- All Flask routes and the rest of the file remain unchanged ---
@bursa_bp.route('/')
def index():
    return render_template('bursa/index.html')

@bursa_bp.route('/scrape', methods=['POST'])
async def bursa_scraper():
    market = request.form['market']
    range_start_str = request.form.get('range_start')
    range_end_str = request.form.get('range_end')
    num_profiles_str = request.form.get('linkedin_profiles')
    linkedin_query_raw = request.form.get('linkedin_query')
    if linkedin_query_raw:
        terms = [term.strip() for term in linkedin_query_raw.strip().splitlines() if term.strip()]
        linkedin_query = " ".join(terms)
    else:
        linkedin_query = 'human resource'
    num_profiles = int(num_profiles_str) if num_profiles_str and num_profiles_str.isdigit() else 3
    market_urls = {
        'main_market': "https://www.bursamalaysia.com/trade/trading_resources/listing_directory/main_market",
        'ace_market': "https://www.bursamalaysia.com/trade/trading_resources/listing_directory/ace_market",
        'leap_market': "https://www.bursamalaysia.com/trade/trading_resources/listing_directory/leap_market"
    }
    market_url = market_urls.get(market)
    if not market_url:
        return jsonify({'error': 'Invalid market selected.'}), 400
    scraped_data = await scrape_bursa_data(market_url, range_start_str, range_end_str, num_profiles, linkedin_query)
    if not scraped_data:
        return jsonify({'error': 'Could not scrape any data.'}), 500
    df = pd.DataFrame(scraped_data)
    output_dir = 'Bursa'
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f'bursa_data_{timestamp}.xlsx'
    output_path = os.path.join(output_dir, filename)
    df.to_excel(output_path, index=False)
    download_url = f'/bursa/download/{filename}'
    return jsonify({'download_url': download_url})

@bursa_bp.route('/download/<filename>')
def download_file(filename):
    path = os.path.join('Bursa', filename)
    return send_file(path, as_attachment=True)