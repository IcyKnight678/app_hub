import pandas as pd
from docx import Document
import os
from datetime import date

# Mapping of Excel column names to Word placeholders
# The script will search for these exact strings in the .docx and replace them
placeholder_mapping = {
    'Registered Name': 'code001',
    'Address1': 'code015',
    'Address2': 'code016',
    'Employer Code': 'code002',
    'Approval No': 'code003',
    'Group Approved': 'code004',
    'Group Claimed': 'code005',
    'Course Title': 'code006',
    'Commenced': 'code008',
    'Ended': 'code009',
    'Training Venue': 'code010',
    'Number of Trainee(s)': 'code011',
    'Total Fee Approved (RM)': 'code012',
    'Total Fee Claimed (RM)': 'code013',
    'code014': 'code014' # Mapping for the current date placeholder
}

def replace_placeholders_in_paragraph(paragraph, row, placeholder_mapping):
    """Replaces placeholders in a paragraph."""
    for run in paragraph.runs:
        text = run.text
        for key, placeholder in placeholder_mapping.items():
            if placeholder in text:
                # Get the value from the row, handle potential missing keys
                replace_value = row.get(key, '')

                # Apply specific formatting based on the key
                if key in ['Group Approved', 'Group Claimed', 'Total Fee Approved (RM)', 'Total Fee Claimed (RM)']:
                    try:
                        # Convert to float and format as currency
                        value = float(replace_value)
                        replace_value = f"RM{value:,.2f}"
                    except (ValueError, TypeError):
                        # Handle cases where the value is not a valid number
                        replace_value = str(replace_value)
                elif key in ['Commenced', 'Ended']:
                    try:
                        # Assuming the date is in a format pandas can understand, e.g., datetime object or string
                        # Convert to datetime and format as "Day Month Year"
                        if isinstance(replace_value, pd.Timestamp):
                            replace_value = replace_value.strftime('%d %B %Y')
                        else:
                            # Attempt to parse string dates
                            replace_value = pd.to_datetime(replace_value).strftime('%d %B %Y')
                    except (ValueError, TypeError):
                        # Handle cases where the value is not a valid date
                        replace_value = str(replace_value)
                elif key == 'code014':
                    # Get the current date and format it
                    replace_value = date.today().strftime('%d %B %Y')
                else:
                    # Default to string conversion for other keys
                    replace_value = str(replace_value)

                text = text.replace(placeholder, replace_value)
        run.text = text

def replace_placeholders_in_table(table, row, placeholder_mapping):
    """Replaces placeholders in a table."""
    for r in table.rows:
        for cell in r.cells:
            for paragraph in cell.paragraphs:
                replace_placeholders_in_paragraph(paragraph, row, placeholder_mapping)

def generate_documents_from_excel(excel_file_path: str, template_file_path: str, output_directory: str):
    """
    Generates Word documents from an Excel file using a template.

    Args:
        excel_file_path: The path to the Excel file.
        template_file_path: The path to the Word template file.
        output_directory: The directory to save the generated documents.

    Returns:
        A list of paths to the generated documents, or None if an error occurs.
    """
    # Ensure output directory exists
    os.makedirs(output_directory, exist_ok=True)

    generated_files = []

    try:
        # Read the Excel file
        df = pd.read_excel(excel_file_path)

        print(f"Successfully read {excel_file_path}. Number of rows: {len(df)}")

        # Iterate over rows and generate documents
        if not df.empty:
            for index, row in df.iterrows():
                try:
                    # Open the template document
                    document = Document(template_file_path)

                    # Replace placeholders in paragraphs
                    for paragraph in document.paragraphs:
                        replace_placeholders_in_paragraph(paragraph, row, placeholder_mapping)

                    # Replace placeholders in tables
                    for table in document.tables:
                        replace_placeholders_in_table(table, row, placeholder_mapping)

                    # Get the value from the 'Registered Name' column for the filename
                    registered_name_value = str(row.get('Registered Name', f'Value_{index}'))
                    # Sanitize the value for filename
                    registered_name_value_sanitized = "".join([c for c in registered_name_value if c.isalnum() or c in (' ', '-')]).rstrip()

                    # Construct the output filename using JD14 and the sanitized registered name
                    output_filename = f'JD14_{registered_name_value_sanitized}.docx'
                    output_path = os.path.join(output_directory, output_filename)

                    # Save the new document
                    document.save(output_path)
                    generated_files.append(output_path)
                    print(f"Generated: {output_path}")
                except Exception as doc_error:
                    print(f"Error generating document for row {index}: {doc_error}")
            return generated_files
        else:
            print("Excel file is empty. No documents to generate.")
            return []

    except FileNotFoundError:
        print(f"Error: Make sure '{excel_file_path}' and '{template_file_path}' exist.")
        return None
    except Exception as e:
        print(f"An error occurred while reading the Excel file: {e}")
        return None

if __name__ == '__main__':
    # Example usage when run as a script
    excel_file = 'word_template/JD14 excel.xlsx'
    template_file = 'word_template/JD14_Company.docx'
    output_dir = 'word_template/Generated Documents_Script'
    generated_files = generate_documents_from_excel(excel_file, template_file, output_dir)
    if generated_files:
        print(f"\nSuccessfully generated {len(generated_files)} documents in '{output_dir}'")
