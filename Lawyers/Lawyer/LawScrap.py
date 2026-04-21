import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from bs4 import BeautifulSoup, NavigableString
import pandas as pd
import time
from playwright.sync_api import sync_playwright
import threading

def scrape_lawyer_data(selected_state, output_label):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)  # Run headless for GUI
            page = browser.new_page()

            # Navigate to the website
            page.goto("https://legaldirectory.malaysianbar.org.my")

            # Select the chosen state in the dropdown
            dropdown_selector = "#state"
            page.wait_for_selector(dropdown_selector, timeout=10000)
            page.select_option(dropdown_selector, value=selected_state)

            # Click the search button
            search_button_selector = "#submit"
            page.wait_for_selector(search_button_selector, timeout=10000)
            page.click(search_button_selector)

            # Wait for the results to load
            time.sleep(1)

            lawyers_data = []
            seen_entries = set()  # Track unique entries

            # Wait for the pagination dropdown to load
            page.wait_for_selector("#lawyerpage", state="visible", timeout=20000)

            # Get the total number of pages
            dropdown_options = page.query_selector_all("#lawyerpage option")
            total_pages = len(dropdown_options)
            output_label.config(text=f"Total pages: {total_pages}. Scraping started...")

            current_page = 1
            while current_page <= total_pages:
                # Select the current page in the dropdown
                page.select_option("#lawyerpage", str(current_page))
                time.sleep(2)  # Allow time for the page to reload

                # Get the page source and parse it with BeautifulSoup
                page_source = page.content()
                soup = BeautifulSoup(page_source, 'html.parser')

                # Extract lawyer details
                containers = soup.find_all("div", class_="tblRow")
                for container in containers:
                    # Extract data
                    name = container.find("span", class_="ftupc ftbold").text.strip() if container.find("span",
                                                                                                        class_="ftupc ftbold") else "N/A"
                    firm = container.find("div", class_="stblCol2").text.strip() if container.find("div",
                                                                                                   class_="stblCol2") else "N/A"

                    # Short address (city, state)
                    short_address = container.find("div", class_="tblCol2").text.strip() if container.find("div",
                                                                                                           class_="tblCol2") else "N/A"

                    # Split city and state from the short address
                    city, state = (short_address.split(",") if "," in short_address else ("N/A", "N/A"))
                    city = city.strip()
                    state = state.strip()

                    # Full address
                    address_element = container.find_next(string="Firm:").find_next("span",
                                                                                    style="text-transform:uppercase;")
                    address = address_element.text.strip() if address_element else "N/A"

                    # Phone extraction
                    phone_element = container.find_next("span", string="Tel:")
                    if phone_element:
                        phone_container = phone_element.find_next("div")
                        if phone_container:
                            raw_phone = phone_container.decode_contents().strip()
                            if "<" in raw_phone and ">" in raw_phone:  # Check if raw_phone resembles HTML
                                phone_soup = BeautifulSoup(raw_phone, "html.parser")
                                phone_list = []
                                for item in phone_soup.contents:
                                    if item.name == "a":
                                        phone_list.append(item.get_text(strip=True))
                                    elif isinstance(item, NavigableString):
                                        text = item.strip()
                                        if text:
                                            phone_list.append(text)
                                phone = " | ".join(phone_list)
                            else:
                                phone = raw_phone
                        else:
                            phone = "N/A"
                    else:
                        phone = "N/A"

                    # Fax extraction
                    fax_element = container.find_next("span", string="Fax:")
                    if fax_element:
                        fax_container = fax_element.find_next("div")
                        if fax_container:
                            raw_fax = fax_container.decode_contents().strip()
                            if "<" in raw_fax and ">" in raw_fax:  # Check if raw_fax resembles HTML
                                fax_soup = BeautifulSoup(raw_fax, "html.parser")
                                fax_list = []
                                for item in fax_soup.contents:
                                    if item.name == "a":
                                        fax_list.append(item.get_text(strip=True))
                                    elif isinstance(item, NavigableString):
                                        text = item.strip()
                                        if text:
                                            fax_list.append(text)
                                fax = " | ".join(fax_list)
                            else:
                                fax = raw_fax
                        else:
                            fax = "N/A"
                    else:
                        fax = "N/A"

                    email = container.find_next(string="Email:").find_next("a").text.strip() if container.find_next(
                        string="Email:") else "N/A"

                    # Skip entries with insufficient information
                    if name == "N/A" or address == "N/A":
                        continue

                    # Create a unique composite key
                    entry = name.lower()

                    # Add unique entries only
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

                output_label.config(text=f"Scraping page {current_page} of {total_pages}...")
                current_page += 1

            browser.close()

        # Deduplicate using pandas (secondary check)
        df = pd.DataFrame(lawyers_data).drop_duplicates()

        # Save to Excel with user-specified location and filename
        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
            title="Save Excel File"
        )
        if file_path:
            df.to_excel(file_path, index=False)
            output_label.config(text=f"Data saved to {file_path}")
        else:
            output_label.config(text="Save operation canceled.")

    except Exception as e:
        output_label.config(text=f"Error: {e}")

def start_scraping():
    selected_state = state_var.get()
    if not selected_state:
        messagebox.showerror("Error", "Please select a state")
        return

    output_label.config(text="Starting scraping...")
    threading.Thread(target=scrape_lawyer_data, args=(selected_state, output_label), daemon=True).start()

# Tkinter UI
app = tk.Tk()
app.title("Lawyer Directory Scraper")
app.geometry("400x300")

# Header
header_label = tk.Label(app, text="Lawyer Directory Scraper", font=("Helvetica", 16))
header_label.pack(pady=10)

# Dropdown for states
state_var = tk.StringVar()
states = {
    "Johore": "Johore",
    "Kedah": "Kedah",
    "Kelantan": "Kelantan",
    "Melaka": "Melaka",
    "Negeri Sembilan": "Negeri Sembilan",
    "Pahang": "Pahang",
    "Perak": "Perak",
    "Perlis": "Perlis",
    "Penang": "Penang",
    "Sabah": "Sabah",
    "Sarawak": "Sarawak",
    "Selangor": "Selangor",
    "Terengganu": "Terengganu",
    "Wilayah Persekutuan Kuala Lumpur": "Wilayah Persekutuan Kuala Lumpur",
    "Wilayah Persekutuan Labuan": "Wilayah Persekutuan Labuan",
    "Wilayah Persekutuan Putrajaya": "Wilayah Persekutuan Putrajaya",
}

tk.Label(app, text="Select State:").pack(pady=10)
state_dropdown = ttk.Combobox(app, textvariable=state_var, values=list(states.keys()), state="readonly")
state_dropdown.pack(pady=10)

# Button to start scraping
scrape_button = tk.Button(app, text="Start Scraping", command=start_scraping, bg="green", fg="white",
                          font=("Helvetica", 12))
scrape_button.pack(pady=10)

# Output label
output_label = tk.Label(app, text="", font=("Helvetica", 10), wraplength=350, justify="center")
output_label.pack(pady=10)

app.mainloop()
