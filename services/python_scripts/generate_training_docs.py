import pandas as pd
from docx import Document
from docx.shared import Inches, Cm
import os
from copy import deepcopy
from datetime import datetime
from docx.shared import Pt # Import Pt for font size
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.table import WD_ROW_HEIGHT_RULE # Import for row height rule

def replace_text_in_document(doc, old_text, new_text):
    for para in doc.paragraphs:
        replace_text_in_paragraph(para, old_text, new_text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    replace_text_in_paragraph(para, old_text, new_text)

def format_nric(nric_value):
    """
    Formats an NRIC string into XXXXXX-XX-XXXX format.
    Assumes nric_value is a 12-digit string.
    """
    if pd.isna(nric_value):
        return ''
    nric_str = str(nric_value).strip()
    if len(nric_str) == 12 and nric_str.isdigit():
        return f"{nric_str[0:6]}-{nric_str[6:8]}-{nric_str[8:12]}"
    return nric_str # Return as is if not 12 digits or not purely numeric

def replace_text_in_paragraph(paragraph, old_text, new_text):
    inline = paragraph.runs
    for i in range(len(inline)):
        if old_text in inline[i].text:
            text = inline[i].text.replace(old_text, new_text)
            inline[i].text = text

def replace_text_in_document_with_font_adjust(doc, old_text, new_text, max_len, default_font_size, small_font_size):
    """
    Replaces text in the document and adjusts font size based on text length.
    This is a heuristic and may not guarantee perfect fit.
    """
    for para in doc.paragraphs:
        replace_text_in_paragraph_with_font_adjust(para, old_text, new_text, max_len, default_font_size, small_font_size)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    replace_text_in_paragraph_with_font_adjust(para, old_text, new_text, max_len, default_font_size, small_font_size)

def replace_text_in_paragraph_with_font_adjust(paragraph, old_text, new_text, max_len, default_font_size, small_font_size):
    inline = paragraph.runs
    for i in range(len(inline)):
        if old_text in inline[i].text:
            # Replace the text
            text = inline[i].text.replace(old_text, new_text)
            inline[i].text = text

            # Adjust font size based on length heuristic
            if len(new_text) > max_len:
                inline[i].font.size = Pt(small_font_size)
            else:
                inline[i].font.size = Pt(default_font_size) # Ensure default size if it was previously shrunk

def set_table_column_widths(table):
    # Define column widths in Cm (adjust as needed)
    # These values are approximate and might need fine-tuning based on the template and content
    # Total usable width for A4 with 2.54cm margins is approx 21cm - (2 * 2.54cm) = 15.92cm
    # Sum of current widths: 1.0 + 4.0 + 4.5 + 2.5 + 2.0 + 1.5 + 3.0 = 18.5 cm. This is too wide.
    # Let's adjust to fit within ~16cm.
    column_widths = [
        Cm(0.8),  # No.
        Cm(3.5),  # Name of Trainee
        Cm(4.0),  # Name of Employer
        Cm(2.0),  # NRIC
        Cm(1.8),  # Citizenship
        Cm(1.2),  # Sex
        Cm(2.5)   # Signature
    ]

    for col_idx, width in enumerate(column_widths):
        if col_idx < len(table.columns):
            table.columns[col_idx].width = width
            # Set vertical alignment for cells in this column to top
            for cell in table.columns[col_idx].cells:
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP

    # Set a fixed height for all rows
    row_height_cm = Cm(1.34) # Adjust as needed
    for row_idx in range(1, len(table.rows)):
        row = table.rows[row_idx]
        row.height = row_height_cm
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

def set_table_header_height(table, header_height_cm):
    if table.rows:
        header_row = table.rows[0]
        header_row.height = header_height_cm
        header_row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

def generate_t3_documents(excel_file_path: str, template_docx_path: str, output_dir: str) -> list:
    """
    Generates T3 Word documents from an Excel file using a template.

    Args:
        excel_file_path: The path to the Excel file.
        template_docx_path: The path to the Word template file (e.g., 'word_template/T3_Company.docx').
        output_dir: The directory to save the generated documents.

    Returns:
        A list of paths to the generated documents.
    """
    generated_files = []

    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)

    # Read the Excel file
    try:
        df = pd.read_excel(excel_file_path, dtype={'NRIC': str})
    except FileNotFoundError:
        print(f"Error: Excel file not found at {excel_file_path}")
        return []
    except Exception as e:
        print(f"An error occurred while reading the Excel file: {e}")
        return []

    grouped_trainees = df.groupby(['Course Title', 'Dates of Training', 'Name of Employer'])

    for (course_title, training_dates, employer_name), group_df in grouped_trainees:
        print(f"Generating document for Course: {course_title}, Dates: {training_dates}, Employer: {employer_name}")

        # Create a new document from the template for each group
        try:
            document = Document(template_docx_path)
        except FileNotFoundError:
            print(f"Error: Word template not found at {template_docx_path}")
            continue # Skip to next group

        current_trainee_table_template_index = 2  # The index of the trainee table in the template

        if len(document.tables) <= current_trainee_table_template_index:
            print(f"Error: Trainee table at index {current_trainee_table_template_index} not found in template {template_docx_path} for course {course_title}")
            continue # Skip this group

        current_table = document.tables[current_trainee_table_template_index]
        set_table_column_widths(current_table)
        set_table_header_height(current_table, Cm(0.87))
        

        trainees_in_current_segment = 0 
        group_trainee_id_counter = 0 

        # Iterate through each trainee in the current group
        for _, trainee_data in group_df.iterrows():
            group_trainee_id_counter += 1

            if trainees_in_current_segment == 6: 
                document.add_page_break()
                

                temp_template_doc_source = Document(template_docx_path)
                num_tables_before_append = len(document.tables)
                
                for element_xml in temp_template_doc_source.element.body:
                    copied_element_xml = deepcopy(element_xml)
                    document.element.body.append(copied_element_xml)
                
                # After appending template content, new tables are part of 'document.tables'.
                expected_new_table_index = num_tables_before_append + current_trainee_table_template_index
                if len(document.tables) <= expected_new_table_index:
                    print(f"Error: Expected trainee table not found at index {expected_new_table_index} after appending template for course {course_title}. Check template structure.")
                    break # Break from processing trainees for this group
                                
                # Apply column widths to the newly appended table
                new_table = document.tables[expected_new_table_index]
                set_table_column_widths(new_table)
                set_table_header_height(new_table, Cm(1.0)) # Set header height for the new table

                trainees_in_current_segment = 0  

            placeholder_base_code = 4 + (trainees_in_current_segment * 7)

            # No. (Overall counter for the group)
            replace_text_in_document(document, f'code{placeholder_base_code:03}', f'{group_trainee_id_counter}.')
            # Name of Trainee
            name_of_trainee = trainee_data.get('Name of Trainee')
            trainee_name_text = '' if pd.isna(name_of_trainee) else str(name_of_trainee)
            replace_text_in_document_with_font_adjust(document, f'code{placeholder_base_code + 1:03}', trainee_name_text, max_len=30, default_font_size=10, small_font_size=8)

            # Name of Employer
            name_of_employer = trainee_data.get('Name of Employer')
            employer_name_text = '' if pd.isna(name_of_employer) else str(name_of_employer)
            replace_text_in_document_with_font_adjust(document, f'code{placeholder_base_code + 2:03}', employer_name_text, max_len=40, default_font_size=10, small_font_size=8)

            # NRIC
            nric = trainee_data.get('NRIC')
            formatted_nric = format_nric(nric)
            replace_text_in_document(document, f'code{placeholder_base_code + 3:03}', formatted_nric)
            # Citizenship
            citizenship = trainee_data.get('Citizenship')
            replace_text_in_document(document, f'code{placeholder_base_code + 4:03}', '' if pd.isna(citizenship) else str(citizenship))
            # Sex
            sex = trainee_data.get('Sex')
            sex_text = '' if pd.isna(sex) else str(sex)
            replace_text_in_document_with_font_adjust(document, f'code{placeholder_base_code + 5:03}', sex_text, max_len=5, default_font_size=12, small_font_size=8)
            # Signature
            Signature = trainee_data.get('Signature')
            Signature_text = '' if pd.isna(Signature) else str(Signature)
            replace_text_in_document_with_font_adjust(document, f'code{placeholder_base_code + 6:03}', Signature_text, max_len=20, default_font_size=10, small_font_size=8)
            
            trainees_in_current_segment += 1
        
        if trainees_in_current_segment > 0: 
            for i in range(trainees_in_current_segment, 6): 
                placeholder_base_code_to_clear = 4 + (i * 7)
                for k in range(7): 
                    replace_text_in_document(document, f'code{placeholder_base_code_to_clear + k:03}', '')
        
        replace_text_in_document(document, 'code001', str(course_title))
        
        # Format training_dates for display (code002)
        formatted_training_date_display = ""
        if pd.isna(training_dates):
            formatted_training_date_display = "" # Empty if date is NaN
            print(f"Warning: Training date is missing for course '{course_title}'. Using empty string for display.")
        else:
            try:
                if hasattr(training_dates, 'strftime'): # Check if it's already a datetime-like object
                    formatted_training_date_display = training_dates.strftime("%d %B %Y").upper()
                else: # Attempt to parse if it's a string or other type
                    formatted_training_date_display = pd.to_datetime(training_dates).strftime("%d %B %Y").upper()
            except Exception as e:
                print(f"Warning: Could not format training date '{training_dates}' for course '{course_title}' for display. Using original string. Error: {e}")
                formatted_training_date_display = str(training_dates).upper() # Fallback to original string, ensure upper
        replace_text_in_document(document, 'code002', formatted_training_date_display)

        # Insert current date for 'code003'
        current_date = datetime.now().strftime("%d %B %Y").upper() # Format as DD MONTH YYYY, all caps.
        replace_text_in_document(document, 'code003', current_date)

        # Save the generated document for the current group
        # Create a safe course title part for the filename
        safe_course_title_part = "".join([c for c in str(course_title) if c.isalnum() or c in (' ', '-')]).rstrip().replace(' ', '_')
        
        # Create a safe employer name part for the filename
        safe_employer_name_part = "".join([c for c in str(employer_name) if c.isalnum() or c in (' ', '-')]).rstrip().replace(' ', '_')


        # Create a safe date part for the filename
        date_filename_segment = ""
        if pd.isna(training_dates):
            date_filename_segment = "UnknownDate"
        elif hasattr(training_dates, 'strftime'):  # It's a datetime-like object
            try:
                date_filename_segment = training_dates.strftime('%Y%m%d')
            except: # Fallback
                date_filename_segment = "".join(c for c in str(training_dates) if c.isalnum()).lower()[:15]
        else:  # It's likely a string or other type
            try:
                # Try to parse to get a consistent YYYYMMDD format for filename
                dt_obj = pd.to_datetime(training_dates)
                date_filename_segment = dt_obj.strftime('%Y%m%d')
            except:
                # Fallback for unparsable strings: sanitize the string representation
                raw_date_str = str(training_dates)
                # Keep only alphanumeric, remove spaces and hyphens after converting them to nothing or underscore
                date_filename_segment = "".join(c for c in raw_date_str if c.isalnum()).lower()[:15]
        
        if not date_filename_segment: # Final fallback if all else fails (e.g. training_dates was an empty string)
             date_filename_segment = "DateNotParsable"

        output_filename = f"T3_{safe_course_title_part}_{safe_employer_name_part}_{date_filename_segment}.docx"
        output_path = os.path.join(output_dir, output_filename)

        document.save(output_path)
        generated_files.append(output_path)
        print(f"Generated: {output_path}")
    
    return generated_files

if __name__ == '__main__':
    # Example usage when run as a script
    excel_file = 'word_template/T3_Company.xlsx'
    template_file = 'word_template/T3_Company.docx'
    output_dir = 'word_template/Generated Documents_Script_T3'
    generated_files = generate_t3_documents(excel_file, template_file, output_dir)
    if generated_files:
        print(f"\nSuccessfully generated {len(generated_files)} documents in '{output_dir}'")
