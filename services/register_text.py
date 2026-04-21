import os
import re
import pandas as pd
import pdfplumber
from flask import (
    Blueprint, flash, redirect, render_template, request, send_from_directory, url_for
)

# Create a Blueprint for the register_text service
register_text_bp = Blueprint(
    'register_text', __name__,
    template_folder='templates',
    static_folder='static'
)

# Define upload and processed file directories
UPLOAD_FOLDER = 'uploads/register_text'
PROCESSED_FOLDER = 'processed/register_text'

# Ensure the upload and processed directories exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(PROCESSED_FOLDER, exist_ok=True)

def process_pdf(input_path, output_path):
    """
    Extracts table data from a PDF, processes it, and saves it as a CSV file.
    """
    all_data = []

    try:
        with pdfplumber.open(input_path) as pdf:
            for page in pdf.pages:
                
                # Find tables to get access to cell bounding boxes, which allows for raw text extraction.
                found_tables = page.find_tables({"text_layout": True})

                for table in found_tables:
                    # Extract table data. Numbers might be converted, so we'll fix the contact column.
                    extracted_rows = table.extract()

                    for i, row_data in enumerate(extracted_rows):
                        # Handle rows that don't have the expected number of columns
                        if len(row_data) < 7:
                            continue

                        # Get the raw text from the contact column (index 5) by using its bounding box.
                        # This avoids pdfplumber's automatic conversion of numbers with leading zeros.
                        if i < len(table.rows) and len(table.rows[i].cells) > 5:
                            contact_cell_bbox = table.rows[i].cells[5]
                            raw_contact_text = page.crop(contact_cell_bbox).extract_text()
                            if raw_contact_text:
                                row_data[5] = raw_contact_text

                        # Now, proceed with processing, using the corrected contact data.
                        cleaned_row = [str(cell).strip() if cell is not None else '' for cell in row_data]

                        # Skip header/empty rows by checking if the first column is a digit
                        if not cleaned_row or not cleaned_row[0].isdigit():
                            continue

                        # Extract fixed columns
                        no = cleaned_row[0]
                        reg_no = cleaned_row[1]
                        member_name = cleaned_row[2]
                        business_address = f"{cleaned_row[3]} {cleaned_row[4]}".strip()
                        
                        # Initialize contact fields
                        tel_no = '-'
                        fax_no = '-'
                        email = '-'

                        # Get the raw content from the 6th column (index 5)
                        contact_cell_content = cleaned_row[5]
                        lines = [line.strip() for line in contact_cell_content.split('\n') if line.strip()]

                        phone_numbers = []
                        email_lines = []
                        found_email_start = False

                        # Iterate through lines to separate phone numbers from the email address.
                        for line in lines:
                            if '@' in line:
                                found_email_start = True
                            
                            if found_email_start:
                                email_lines.append(line)
                            else:
                                phone_numbers.append(line)

                        # Join all email parts.
                        if email_lines:
                            email = "".join(email_lines)

                        # Assign the first number to Tel. No and the second to Fax No.
                        if len(phone_numbers) > 0:
                            tel_no = phone_numbers[0]
                        if len(phone_numbers) > 1:
                            fax_no = phone_numbers[1]
                        
                        # Business State is in the 7th column (index 6)
                        business_state = cleaned_row[6]

                        all_data.append([
                            no, reg_no, member_name, business_address, 
                            tel_no, fax_no, email, business_state
                        ])

        if all_data:
            header = [
                'No.', 'Reg. No', 'Member Name', 'Business Address', 
                'Tel. No.', 'Fax No.', 'Email', 'Business State'
            ]
            # Create a DataFrame, ensuring all data is treated as strings to preserve leading zeros.
            df = pd.DataFrame(all_data, columns=header).astype(str)
            df.to_csv(output_path, index=False)
            return True
        else:
            return False
            
    except Exception as e:
        print(f"An error occurred: {e}")
        return False

@register_text_bp.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file part')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No selected file')
            return redirect(request.url)
        
        if file and file.filename.endswith('.pdf'):
            filename = file.filename
            input_path = os.path.join(UPLOAD_FOLDER, filename)
            output_filename = os.path.splitext(filename)[0] + '.csv'
            output_path = os.path.join(PROCESSED_FOLDER, output_filename)
            
            file.save(input_path)
            
            if process_pdf(input_path, output_path):
                return redirect(url_for('register_text.download_file', filename=output_filename))
            else:
                flash('Could not process the PDF. Please check the file format.')
                return redirect(request.url)

    return render_template('register_text/index.html')

@register_text_bp.route('/download/<filename>')
def download_file(filename):
    """
    Serves the processed file for download.
    """
    return send_from_directory(os.path.abspath(PROCESSED_FOLDER), filename, as_attachment=True)
