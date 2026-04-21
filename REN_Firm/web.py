import asyncio
import pandas as pd
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
from bs4 import BeautifulSoup
import re
from urllib.parse import quote_plus
from multiprocessing import Pool

async def get_contact_details(firm_name):
    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        # Set a 10-second timeout for all page operations
        page.set_default_timeout(10000)

        phone_numbers = set()
        emails = set()

        try:
            # Go to DuckDuckGo and search for the firm name
            encoded_firm_name = quote_plus(firm_name)
            await page.goto(f"https://duckduckgo.com/?q={encoded_firm_name} website")

            # Click on the first search result link
            first_link = await page.query_selector('article[data-testid="result"] h2 a')
            if first_link:
                await first_link.click()
                await page.wait_for_load_state('networkidle')
                
                soup = BeautifulSoup(await page.content(), 'lxml')
                
                phone_regex = re.compile(r'[\d\s\-\(\)+]{8,}')
                email_regex = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
                
                def find_details(soup_obj):
                    for text in soup_obj.stripped_strings:
                        # Find phone numbers
                        phone_matches = phone_regex.findall(text)
                        for match in phone_matches:
                            sanitized_number = re.sub(r'[\s\-\(\)\+]', '', match)
                            if 8 <= len(sanitized_number) <= 15 and (sanitized_number.startswith('0') or sanitized_number.startswith('6')):
                                phone_numbers.add(sanitized_number)
                        
                        # Find emails
                        email_matches = email_regex.findall(text)
                        for email in email_matches:
                            emails.add(email)

                find_details(soup)

                # Try to find contact pages if not enough details are found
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

def main(file_path):
    df = pd.read_excel(file_path)
    
    if "Name" not in df.columns:
        print("Error: 'Name' column not found in the Excel file.")
        return

    firm_names = df["Name"].tolist()
    
    with Pool(4) as p:
        results = p.map(scrape_firm, firm_names)

    # Add the phone numbers to the DataFrame
    for i in range(3):
        col_name = f"Contact_{i+1}"
        df[col_name] = [res['numbers'][i] if i < len(res['numbers']) else None for res in results]

    # Add the emails to the DataFrame
    for i in range(3):
        col_name = f"Email_{i+1}"
        df[col_name] = [res['emails'][i] if i < len(res['emails']) else None for res in results]

    # Save the updated DataFrame to the same Excel file
    df.to_excel(file_path, index=False)
    print(f"Successfully updated {file_path}")
