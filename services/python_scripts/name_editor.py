import os
import asyncio
import pandas as pd
import random
import string
import base64
from bs4 import BeautifulSoup
from openai import OpenAI
from dotenv import load_dotenv
from PIL import Image
import io
from playwright.async_api import async_playwright

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPEN_ROUTER_API_KEY")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

if not OPENROUTER_API_KEY:
    raise ValueError("OPEN_ROUTER_API_KEY not found in .env file. Please set it.")

def get_openrouter_client():
    return OpenAI(base_url=OPENROUTER_BASE_URL, api_key=OPENROUTER_API_KEY, default_headers={"HTTP-Referer": "https://excelapps.my", "X-Title": "Excel Apps"})

def image_to_base64(image):
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')

async def solve_captcha_with_gemini(image_path):
    """
    Analyzes a CAPTCHA image using the OpenRouter API (google/gemini-2.5-flash-lite) and returns the recognized text.
    """
    try:
        client = get_openrouter_client()
        img = Image.open(image_path)
        b64_img = image_to_base64(img)
        prompt = "What is the text in this CAPTCHA image? Only return the text, no other words."
        response = client.chat.completions.create(
            model="google/gemini-2.5-flash",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}}
                    ]
                }
            ]
        )
        captcha_text = response.choices[0].message.content.strip()
        return captcha_text
    except Exception as e:
        print(f"Error solving CAPTCHA with OpenRouter: {e}")
        return None

async def automate_spr_semakan(nric_number):
    """
    Automates the SPR Semakan process.
    Returns:
    - The extracted name (str) on success.
    - "RECORD_NOT_FOUND" (str) if the record is explicitly not found.
    - None for other errors (e.g., CAPTCHA failure, timeout).
    """
    MAX_RETRIES = 2
    RETRY_DELAY_SECONDS = 5
    result_value = None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        try:
            for attempt in range(MAX_RETRIES + 1):
                print(f"Processing NRIC: {nric_number} (Attempt {attempt + 1}/{MAX_RETRIES + 1})")
                await page.goto("https://mysprsemak.spr.gov.my/semakan/daftarPemilih")

                await page.fill('input[placeholder="No. Kad Pengenalan/No. Perkhidmatan (Tentera/Polis)"]', str(nric_number))

                captcha_image_selector = 'img[src*="captcha"]'
                await page.wait_for_selector(captcha_image_selector, state='visible', timeout=10000)
                captcha_element = await page.query_selector(captcha_image_selector)
                if not captcha_element:
                    print(f"CAPTCHA element not found for NRIC {nric_number} on attempt {attempt + 1}.")
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
                        continue
                    else:
                        break

                captcha_dir = "Sub/captcha_image"
                os.makedirs(captcha_dir, exist_ok=True)
                random_filename = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
                captcha_image_path = os.path.join(captcha_dir, f"{random_filename}.png")
                
                await captcha_element.screenshot(path=captcha_image_path)
                print(f"CAPTCHA image saved to {captcha_image_path}")

                solved_captcha_text = await solve_captcha_with_gemini(captcha_image_path)

                if solved_captcha_text:
                    sanitized_captcha_text = "".join(filter(str.isdigit, solved_captcha_text))
                    await page.fill('input[placeholder="Aksara Captcha"]', sanitized_captcha_text)
                    await asyncio.sleep(1)
                    await page.locator('input[type="submit"][value="Semak"]').click()

                    try:
                        await page.wait_for_load_state('networkidle', timeout=30000)
                        print(f"Page loaded after submission for NRIC {nric_number}, attempt {attempt + 1}.")
                    except Exception as load_ex:
                        print(f"Timeout or error waiting for page load after submission for NRIC {nric_number}, attempt {attempt + 1}: {load_ex}")
                        if attempt < MAX_RETRIES:
                            await asyncio.sleep(RETRY_DELAY_SECONDS)
                            continue
                        else:
                            break

                    page_content = await page.content()
                    soup = BeautifulSoup(page_content, 'html.parser')
                    
                    name_element = soup.find('td', class_="w-5/6 text-left py-3 px-4 border-l border")
                    if name_element:
                        result_value = name_element.get_text(strip=True)
                        print(f"Extracted Name for {nric_number}: {result_value}")
                        break

                    error_message_element = soup.find('strong', class_="text-red-600")
                    if error_message_element and "rekod tidak ditemui" in error_message_element.get_text(strip=True).lower():
                        print(f"Confirmed: 'Rekod tidak ditemui' for NRIC {nric_number}.")
                        result_value = "RECORD_NOT_FOUND"
                        break
                    
                    else:
                        print(f"Name element not found and no specific error message detected for NRIC {nric_number} (Attempt {attempt + 1}).")
                        if attempt < MAX_RETRIES:
                            print(f"Retrying NRIC {nric_number}...")
                            await asyncio.sleep(RETRY_DELAY_SECONDS)
                        else:
                            print(f"Failed to find name or specific error after {MAX_RETRIES + 1} attempts for NRIC {nric_number}.")
                
                else:
                    print(f"Failed to solve CAPTCHA for NRIC {nric_number} (Attempt {attempt + 1}).")
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
                    else:
                        print(f"Failed to solve CAPTCHA after {MAX_RETRIES + 1} attempts for NRIC {nric_number}.")
                        break
                
                if result_value is not None:
                    break
            
        except Exception as e:
            print(f"An overarching error occurred during automation for NRIC {nric_number}: {e}")
            error_screenshot_path = f"error_{nric_number}.png"
            try:
                await page.screenshot(path=error_screenshot_path)
                print(f"Screenshot saved to {error_screenshot_path} on error for NRIC {nric_number}.")
            except Exception as se:
                print(f"Could not save screenshot on error for NRIC {nric_number}: {se}")
        finally:
            await asyncio.sleep(2) 
            await browser.close()
        
        return result_value

async def worker_process_chunk(nric_chunk_df, worker_id, nric_col_name, original_idx_col_name):
    """
    A worker that processes a chunk of NRICs.
    Returns a list of (original_dataframe_index, result) tuples.
    """
    processed_results = []
    num_in_chunk = len(nric_chunk_df)
    print(f"Worker {worker_id}: Starting processing for a chunk of {num_in_chunk} NRICs.")

    for i, (_idx_in_chunk_df, row_data) in enumerate(nric_chunk_df.iterrows()):
        original_main_df_index = row_data[original_idx_col_name]
        nric_value = row_data[nric_col_name]
        
        print(f"Worker {worker_id}: Processing item {i+1}/{num_in_chunk} (Original Index: {original_main_df_index})")

        if pd.isna(nric_value) or str(nric_value).strip() == "" or str(nric_value).strip().upper() == "ERROR":
            print(f"Worker {worker_id}: Skipping empty or already marked as ERROR NRIC at Original Index {original_main_df_index}")
            processed_results.append((original_main_df_index, None))
            continue
        
        nric_str = str(nric_value)
        if nric_str.endswith(".0"):
            nric_str = nric_str[:-2]

        automation_result = await automate_spr_semakan(nric_str)
        processed_results.append((original_main_df_index, automation_result))
        
    print(f"Worker {worker_id}: Finished processing its chunk of {num_in_chunk} NRICs.")
    return processed_results

async def process_excel_for_names(input_excel_path: str, output_excel_path: str):
    """
    Reads an Excel file, processes NRICs to verify names, and saves the updated data.
    """
    nric_column_name = "NRIC"
    name_column_to_update = "Name of Trainee"
    original_index_col = "original_df_index" 

    try:
        df = pd.read_excel(input_excel_path, dtype={nric_column_name: str})
    except FileNotFoundError:
        print(f"Error: The file '{input_excel_path}' was not found.")
        raise
    except Exception as e:
        print(f"Error reading Excel file: {e}")
        raise

    if nric_column_name not in df.columns:
        raise ValueError(f"Error: Column '{nric_column_name}' not found in the Excel file.")

    if df.empty:
        print("Input DataFrame is empty. Saving original data and exiting.")
        df.to_excel(output_excel_path, index=False)
        return
        
    df[original_index_col] = df.index 

    total_rows = len(df)
    print(f"Starting processing for {total_rows} rows from {input_excel_path}...")

    MAX_CONCURRENT_WORKERS = 8
    
    actual_num_workers = min(MAX_CONCURRENT_WORKERS, total_rows)
    if actual_num_workers == 0:
        print("No data to process. Saving original data.")
        df.drop(columns=[original_index_col], inplace=True, errors='ignore')
        df.to_excel(output_excel_path, index=False)
        return

    df_chunks = [df.iloc[i::actual_num_workers] for i in range(actual_num_workers)]
    
    worker_tasks = []
    for i, chunk_df in enumerate(df_chunks):
        if not chunk_df.empty:
            worker_tasks.append(worker_process_chunk(chunk_df, i, nric_column_name, original_index_col))

    print(f"Distributing work across {len(worker_tasks)} worker tasks.")
    
    all_workers_results = await asyncio.gather(*worker_tasks)
    print("\nAll worker tasks completed.")

    print(f"Updating Excel file with verified names and saving to {output_excel_path}...")
    
    for single_worker_results_list in all_workers_results:
        for original_df_idx_val, result in single_worker_results_list:
            if result == "RECORD_NOT_FOUND":
                # If record not found, update the NRIC cell to "ERROR".
                df.loc[original_df_idx_val, nric_column_name] = "ERROR"
                # ### MODIFIED ### The line that cleared the name has been removed.
                # The original name in the 'Name of Trainee' column will be preserved.
            
            elif pd.notna(result):
                # If a valid name was returned, update the 'Name of Trainee' column.
                df.loc[original_df_idx_val, name_column_to_update] = result
            
            # If result is None (due to other errors), do nothing and leave the row as is.

    df.drop(columns=[original_index_col], inplace=True, errors='ignore')

    try:
        df.to_excel(output_excel_path, index=False)
        print(f"Successfully saved updated Excel file to {output_excel_path}")
    except Exception as e:
        print(f"Error saving updated Excel file: {e}")
        
if __name__ == "__main__":
    # Example usage:
    # Ensure 'Sub/T3_Company_Updated.xlsx' exists with 'NRIC' and 'Name of Trainee' columns.
    asyncio.run(process_excel_for_names("Sub/T3_Company_Updated.xlsx", "Sub/T3_Company_Verified.xlsx"))