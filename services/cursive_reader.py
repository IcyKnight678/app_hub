from flask import Blueprint, request, render_template, jsonify, send_file
import os
from openai import OpenAI
from dotenv import load_dotenv
from PIL import Image
from pdf2image import convert_from_path
import io
import pandas as pd
import json
import base64
import re
import zipfile
import shutil
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from docx import Document
from datetime import datetime

cursive_reader_bp = Blueprint('cursive_reader', __name__,
                                template_folder='templates',
                                static_folder='static')

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}

# Default template path
DEFAULT_TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), '..', 'Cursiv reader', 'files', 'CursiveTemp.docx')

load_dotenv()
OPENROUTER_API_KEY = os.environ.get("OPEN_ROUTER_API_KEY")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

def get_openrouter_client():
    return OpenAI(base_url=OPENROUTER_BASE_URL, api_key=OPENROUTER_API_KEY, default_headers={"HTTP-Referer": "https://excelapps.my", "X-Title": "Excel Apps"})

def image_to_base64(image):
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')

def call_openrouter_vision(client, prompt, image):
    b64_img = image_to_base64(image)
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
    return response.choices[0].message.content

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@cursive_reader_bp.route('/')
def index():
    return render_template('cursive_reader/index.html')


def process_feedback_image(image, client, prompt, file_filename, page_num, total_pages):
    """Process a single feedback form image and extract data."""
    try:
        print(f"  Processing feedback page {page_num}/{total_pages} for file {file_filename}")
        response_text = call_openrouter_vision(client, prompt, image)
        json_response_text = response_text.strip().replace('```json', '').replace('```', '')
        data = json.loads(json_response_text)
        return data
    except json.JSONDecodeError:
        print(f"Warning: Could not decode JSON for a page in file {file_filename}")
        return None
    except Exception as e:
        print(f"An error occurred while processing a page in file {file_filename}: {e}")
        return None


def extract_participant_info(pdf_path, client):
    """Extract course details and participant-company mapping from participant list PDF."""
    try:
        images = convert_from_path(pdf_path)
        if not images:
            return None
        
        prompt = """
Analyze this participant list document and extract the following information as JSON:

{
    "course_title": "The course title from the document",
    "trainer": "The trainer name",
    "date": "The date of the course",
    "time": "The time of the course", 
    "venue": "The venue/location if available, otherwise empty string",
    "companies": ["List of unique company names mentioned"],
    "participants": [
        {
            "name": "Participant full name",
            "company": "Their company name",
            "designation": "Their job title/designation if available"
        }
    ]
}

Extract ALL participants from the document. For the participant names, use the exact names as written.
Return ONLY valid JSON, no other text.
"""
        
        all_participants = []
        course_info = None
        
        for i, image in enumerate(images):
            print(f"  Extracting participant info from page {i+1}/{len(images)}")
            response_text = call_openrouter_vision(client, prompt, image)
            json_text = response_text.strip().replace('```json', '').replace('```', '')
            data = json.loads(json_text)
            
            if course_info is None:
                course_info = {
                    'course_title': data.get('course_title', ''),
                    'trainer': data.get('trainer', ''),
                    'date': data.get('date', ''),
                    'time': data.get('time', ''),
                    'venue': data.get('venue', '')
                }
            
            if 'participants' in data:
                all_participants.extend(data['participants'])
        
        # Build name-to-company mapping
        name_to_company = {}
        companies = set()
        for p in all_participants:
            name = p.get('name', '').strip()
            company = p.get('company', '').strip()
            if name:
                name_to_company[name.lower()] = company
                if company:
                    companies.add(company)
        
        course_info['companies'] = list(companies)
        course_info['name_to_company'] = name_to_company
        course_info['participants'] = all_participants
        
        return course_info
        
    except Exception as e:
        print(f"Error extracting participant info: {e}")
        return None


def normalize_name(name):
    """Normalize a name for matching by handling Malaysian name variations.
    
    Handles: BT/Binti, B./Bin, A/L, A/P, S/O, D/O, titles, @ aliases, etc.
    """
    if not name:
        return ""
    
    # Convert to lowercase
    normalized = name.lower().strip()
    
    # Remove common titles
    titles = ['dato\'', 'datuk', 'datin', 'tan sri', 'puan sri', 
              'tun', 'toh puan', 'dr.', 'dr', 'prof.', 'prof',
              'haji', 'hajjah', 'hj.', 'hjh.', 'hj', 'hjh',
              'encik', 'en.', 'puan', 'pn.', 'cik', 'mr.', 'mrs.', 'ms.']
    for title in titles:
        normalized = normalized.replace(title + ' ', '')
        if normalized.startswith(title):
            normalized = normalized[len(title):].strip()
    
    # Handle @ alias (e.g., "Ahmad @ Ali" -> take first name)
    if ' @ ' in normalized:
        normalized = normalized.split(' @ ')[0]
    
    # Replace common abbreviations with full forms for consistent matching
    replacements = [
        (' bt ', ' binti '),
        (' bte ', ' binti '),   # alternate spelling
        (' b. ', ' bin '),
        (' b ', ' bin '),
        (' a/l ', ' bin '),     # anak lelaki (Malay)
        (' a/p ', ' binti '),   # anak perempuan (Malay)
        (' s/o ', ' bin '),     # son of (Indian)
        (' d/o ', ' binti '),   # daughter of (Indian)
        (' a.k ', ' anak '),
        (' anak ', ' bin '),    # normalize to bin for matching
    ]
    
    for abbrev, full in replacements:
        normalized = normalized.replace(abbrev, full)
    
    # Handle if at start of string
    start_replacements = [
        ('bt ', 'binti '),
        ('bte ', 'binti '),
        ('b. ', 'bin '),
    ]
    for start, replacement in start_replacements:
        if normalized.startswith(start):
            normalized = replacement + normalized[len(start):]
            break
    
    # Remove extra spaces
    normalized = ' '.join(normalized.split())
    
    return normalized


def match_feedback_to_company(feedback_data, name_to_company):
    """Add company information to each feedback entry.
    
    Uses name matching with normalization to handle BT/Binti, B./Bin variations.
    If company is 'Personal', we use the participant's name as their company.
    """
    # Pre-normalize participant list names
    normalized_name_to_company = {}
    for name, company in name_to_company.items():
        normalized = normalize_name(name)
        normalized_name_to_company[normalized] = company
    
    for entry in feedback_data:
        name = (entry.get('Name') or '').strip()
        normalized_feedback_name = normalize_name(name)
        
        # Try exact match with normalized name
        company = normalized_name_to_company.get(normalized_feedback_name, '')
        
        # Try partial matching if no exact match
        if not company:
            for participant_name, participant_company in normalized_name_to_company.items():
                # Check if key parts of names match
                if normalized_feedback_name in participant_name or participant_name in normalized_feedback_name:
                    company = participant_company
                    break
                
                # Also try matching without bin/binti (just first and last name parts)
                feedback_parts = set(normalized_feedback_name.replace('binti', '').replace('bin', '').split())
                participant_parts = set(participant_name.replace('binti', '').replace('bin', '').split())
                
                # If significant overlap in name parts, consider it a match
                common_parts = feedback_parts & participant_parts
                if len(common_parts) >= 2:  # At least 2 name parts match
                    company = participant_company
                    break
        
        # Handle 'Personal' case - use participant's name as their company
        if company and company.lower() == 'personal':
            entry['Company'] = name  # Use participant's actual name (original format)
            entry['IsPersonal'] = True
        else:
            entry['Company'] = company if company else 'Unknown'
            entry['IsPersonal'] = False
    
    return feedback_data


def tally_ratings(feedback_data, company_filter=None):
    """
    Calculate rating counts for each assessment question.
    Returns a dict with question keys and counts for ratings 1-5.
    """
    rating_columns = [
        'The_contents_were_clear_and_easy_to_understand',
        'The_course_objectives_were_successfully_achieved',
        'The_course_material_were_enough_and_helpful',
        'The_class_environment_enabled_me_to_learn',
        'My_learning_was_enhanced_by_the_knowledge',
        'I_was_well_engaged_during_the_session',
        'The_course_exposed_me_to_new_knowledge',
        'I_understand_how_to_apply_what_I_learned',
        'The_duration_of_the_course_was_just_right',
        'I_would_recommend_this_course_to_my_colleagues'
    ]
    
    # Filter by company if specified
    if company_filter:
        filtered_data = [d for d in feedback_data if d.get('Company') == company_filter]
    else:
        filtered_data = feedback_data
    
    tallies = {}
    for col in rating_columns:
        tallies[col] = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
        for entry in filtered_data:
            rating = entry.get(col)
            if rating:
                try:
                    rating_int = int(rating)
                    if 1 <= rating_int <= 5:
                        tallies[col][rating_int] += 1
                except (ValueError, TypeError):
                    pass
    
    return tallies


def compile_text_responses(feedback_data, company_filter=None):
    """Collect text responses from feedback data."""
    text_columns = [
        'What_did_you_like_most_about_the_course',
        'If_you_could_change_one_thing_about_this_course_what_would_it_be',
        'Additional_comments_or_suggestions',
        'What_other_courses_would_you_like_to_attend_in_the_future'
    ]
    
    # Filter by company if specified
    if company_filter:
        filtered_data = [d for d in feedback_data if d.get('Company') == company_filter]
    else:
        filtered_data = feedback_data
    
    responses = {}
    for col in text_columns:
        responses[col] = []
        for entry in filtered_data:
            text = entry.get(col)
            if text and str(text).strip() and str(text).strip().lower() not in ['nan', 'none', '', 'na', 'n/a', '-', 'tiada']:
                responses[col].append(str(text).strip())
    
    return responses


def sanitize_filename(name):
    """Remove or replace characters that are invalid in filenames."""
    # Remove or replace invalid characters
    sanitized = re.sub(r'[<>:"/\\|?*]', '', name)
    # Replace spaces with empty string for camelCase style
    sanitized = sanitized.replace(' ', '')
    return sanitized


def generate_word_document(template_path, output_path, course_info, tallies, text_responses, company_name):
    """Generate a Word document from template with the provided data."""
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    
    try:
        doc = Document(template_path)
        
        # Helper function to set font formatting
        def set_cell_font(cell, text, font_name='Arial', font_size=12, center=False):
            cell.text = ''
            para = cell.paragraphs[0]
            if center:
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run(text)
            run.font.name = font_name
            run.font.size = Pt(font_size)
            # Set font for East Asian text as well
            run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
            # Remove paragraph spacing
            para.paragraph_format.space_before = Pt(0)
            para.paragraph_format.space_after = Pt(0)
        
        # Fill Table 0 (Header info) - 6 rows with colon column in between
        # Now: Cell 0 = Label, Cell 1 = ":", Cell 2 = Value
        if len(doc.tables) > 0:
            header_table = doc.tables[0]
            
            header_data = [
                (0, company_name),
                (1, course_info.get('course_title', '')),
                (2, course_info.get('date', '')),
                (3, course_info.get('time', '')),
                (4, course_info.get('venue', '')),
                (5, course_info.get('trainer', ''))
            ]
            
            for row_idx, value in header_data:
                if row_idx < len(header_table.rows) and len(header_table.rows[row_idx].cells) > 2:
                    # Value goes in cell index 2 (after colon column)
                    set_cell_font(header_table.rows[row_idx].cells[2], value, 'Arial', 12)
        
        # Fill Table 1 (Ratings) - map row indices to rating columns
        if len(doc.tables) > 1:
            ratings_table = doc.tables[1]
            
            # Row mapping: row index -> rating column key
            row_mapping = {
                4: 'The_contents_were_clear_and_easy_to_understand',
                5: 'The_course_objectives_were_successfully_achieved',
                6: 'The_course_material_were_enough_and_helpful',
                7: 'The_class_environment_enabled_me_to_learn',
                9: 'My_learning_was_enhanced_by_the_knowledge',
                10: 'I_was_well_engaged_during_the_session',
                11: 'The_course_exposed_me_to_new_knowledge',
                12: 'I_understand_how_to_apply_what_I_learned',
                14: 'The_duration_of_the_course_was_just_right',
                16: 'I_would_recommend_this_course_to_my_colleagues'
            }
            
            for row_idx, col_key in row_mapping.items():
                if row_idx < len(ratings_table.rows):
                    row = ratings_table.rows[row_idx]
                    if col_key in tallies:
                        # Columns 1-5 are for ratings 1-5
                        for rating in range(1, 6):
                            if rating < len(row.cells):
                                count = tallies[col_key].get(rating, 0)
                                count_text = str(count) if count > 0 else ''
                                # Set with Arial 10, centered
                                set_cell_font(row.cells[rating], count_text, 'Arial', 10, center=True)
        
        # Fill text response placeholders with proper Word numbered list formatting
        placeholder_mapping = {
            'A-0001': 'What_did_you_like_most_about_the_course',
            'A-0002': 'If_you_could_change_one_thing_about_this_course_what_would_it_be',
            'A-0003': 'Additional_comments_or_suggestions',
            'A-0004': 'What_other_courses_would_you_like_to_attend_in_the_future'
        }
        
        def create_numbering_part(doc):
            """Ensure the document has a numbering part and return a new numId."""
            from docx.oxml import OxmlElement
            from docx.oxml.ns import nsmap
            
            # Check if numbering part exists
            numbering_part = doc.part.numbering_part
            if numbering_part is None:
                # Create new numbering part
                from docx.parts.numbering import NumberingPart
                numbering_part = NumberingPart.new()
                doc.part.relate_to(numbering_part, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering')
            
            numbering = numbering_part.numbering_definitions._numbering
            
            # Find the highest numId currently used
            max_num_id = 0
            for num in numbering.findall(qn('w:num')):
                num_id = int(num.get(qn('w:numId')))
                if num_id > max_num_id:
                    max_num_id = num_id
            
            # Create abstract numbering definition
            abstract_num_id = max_num_id + 1
            abstractNum = OxmlElement('w:abstractNum')
            abstractNum.set(qn('w:abstractNumId'), str(abstract_num_id))
            
            # Create level 0 (the only level we need)
            lvl = OxmlElement('w:lvl')
            lvl.set(qn('w:ilvl'), '0')
            
            start = OxmlElement('w:start')
            start.set(qn('w:val'), '1')
            lvl.append(start)
            
            numFmt = OxmlElement('w:numFmt')
            numFmt.set(qn('w:val'), 'decimal')
            lvl.append(numFmt)
            
            lvlText = OxmlElement('w:lvlText')
            lvlText.set(qn('w:val'), '%1.')  # Number followed by period (tab comes after)
            lvl.append(lvlText)
            
            # Use tab after number - this makes 1. and 11. align to same position
            suff = OxmlElement('w:suff')
            suff.set(qn('w:val'), 'tab')  # Tab after number for consistent alignment
            lvl.append(suff)
            
            lvlJc = OxmlElement('w:lvlJc')
            lvlJc.set(qn('w:val'), 'left')
            lvl.append(lvlJc)
            
            # Set font for the numbers (Arial 12pt)
            rPr = OxmlElement('w:rPr')
            rFonts = OxmlElement('w:rFonts')
            rFonts.set(qn('w:ascii'), 'Arial')
            rFonts.set(qn('w:hAnsi'), 'Arial')
            rFonts.set(qn('w:eastAsia'), 'Arial')
            rPr.append(rFonts)
            sz = OxmlElement('w:sz')
            sz.set(qn('w:val'), '24')  # 12pt = 24 half-points
            rPr.append(sz)
            szCs = OxmlElement('w:szCs')
            szCs.set(qn('w:val'), '24')
            rPr.append(szCs)
            lvl.append(rPr)
            
            # Set hanging indent and tab stop for aligned text
            pPr = OxmlElement('w:pPr')
            ind = OxmlElement('w:ind')
            ind.set(qn('w:left'), '450')  # Text starts at this position
            ind.set(qn('w:hanging'), '450')  # Number hangs back from this position
            pPr.append(ind)
            
            # Add tab stop at same position as left indent
            tabs = OxmlElement('w:tabs')
            tab = OxmlElement('w:tab')
            tab.set(qn('w:val'), 'num')
            tab.set(qn('w:pos'), '450')  # Tab stop at 450 twips
            tabs.append(tab)
            pPr.append(tabs)
            
            lvl.append(pPr)
            
            abstractNum.append(lvl)
            numbering.insert(0, abstractNum)
            
            # Create num element referencing the abstract
            num = OxmlElement('w:num')
            num.set(qn('w:numId'), str(abstract_num_id))
            abstractNumId = OxmlElement('w:abstractNumId')
            abstractNumId.set(qn('w:val'), str(abstract_num_id))
            num.append(abstractNumId)
            numbering.append(num)
            
            return abstract_num_id
        
        def apply_numbering_to_para(para, num_id):
            """Apply numbering to a paragraph."""
            pPr = para._element.get_or_add_pPr()
            numPr = OxmlElement('w:numPr')
            ilvl = OxmlElement('w:ilvl')
            ilvl.set(qn('w:val'), '0')
            numId = OxmlElement('w:numId')
            numId.set(qn('w:val'), str(num_id))
            numPr.append(ilvl)
            numPr.append(numId)
            pPr.insert(0, numPr)
        
        def create_numbered_list(doc, para, responses, num_id):
            """Replace paragraph with Word-style numbered list paragraphs."""
            if not responses:
                # Clear the placeholder
                para.clear()
                return
            
            # Get the paragraph's parent element and index
            parent = para._element.getparent()
            para_index = list(parent).index(para._element)
            
            # Remove the original placeholder paragraph
            parent.remove(para._element)
            
            # Insert new paragraphs with numbering
            for idx, resp in enumerate(responses):
                # Create a new paragraph
                new_para = doc.add_paragraph()
                
                # Remove paragraph spacing
                new_para.paragraph_format.space_before = Pt(0)
                new_para.paragraph_format.space_after = Pt(0)
                
                # Apply numbering
                apply_numbering_to_para(new_para, num_id)
                
                # Add the response text
                run = new_para.add_run(resp)
                run.font.name = 'Arial'
                run.font.size = Pt(12)
                run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Arial')
                
                # Move this paragraph to the correct position
                parent.insert(para_index + idx, new_para._element)
        
        # Replace placeholders in paragraphs (need to iterate over a copy since we're modifying)
        # Create a new numbering for each section so numbers reset
        paragraphs_to_process = list(doc.paragraphs)
        for para in paragraphs_to_process:
            for placeholder, col_key in placeholder_mapping.items():
                if placeholder in para.text:
                    responses = text_responses.get(col_key, [])
                    if responses:
                        # Create a new numbering definition for this section (resets to 1)
                        try:
                            num_id = create_numbering_part(doc)
                        except Exception as e:
                            print(f"Warning: Could not create numbering part: {e}")
                            num_id = 1
                        create_numbered_list(doc, para, responses, num_id)
                    else:
                        para.clear()
                    break
        
        # Note: Table placeholders handled separately - they don't use numbered lists
        
        # Remove all images/pictures from the document
        # Images are stored as inline shapes and drawing elements
        for paragraph in doc.paragraphs:
            for run in paragraph.runs:
                # Get the underlying XML element
                run_element = run._element
                # Find and remove all drawing elements (contains images)
                drawings = run_element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing')
                for drawing in drawings:
                    drawing.getparent().remove(drawing)
                # Also remove inline pictures
                pictures = run_element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pict')
                for pict in pictures:
                    pict.getparent().remove(pict)
        
        # Also check tables for images
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run_element = run._element
                            drawings = run_element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing')
                            for drawing in drawings:
                                drawing.getparent().remove(drawing)
                            pictures = run_element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pict')
                            for pict in pictures:
                                pict.getparent().remove(pict)
        
        doc.save(output_path)
        return True
        
    except Exception as e:
        print(f"Error generating Word document: {e}")
        return False


@cursive_reader_bp.route('/upload', methods=['POST'])
def upload_file():
    """Step 1: Extract data from PDFs and return Excel for verification."""
    
    # Check for required files
    if 'feedback_files[]' not in request.files:
        return jsonify({"error": "No feedback files uploaded"}), 400
    
    if 'participant_list' not in request.files:
        return jsonify({"error": "No participant list uploaded"}), 400
    
    feedback_files = request.files.getlist('feedback_files[]')
    participant_file = request.files.get('participant_list')
    
    if not feedback_files or all(f.filename == '' for f in feedback_files):
        return jsonify({"error": "No feedback files selected"}), 400
    
    if not participant_file or participant_file.filename == '':
        return jsonify({"error": "No participant list selected"}), 400

    all_feedback_data = []
    filepaths_to_delete = []
    
    try:
        client = get_openrouter_client()
        
        # ========================================
        # Step 1: Extract participant info from participant list PDF
        # ========================================
        print("Step 1: Processing participant list...")
        participant_filepath = os.path.join(UPLOAD_FOLDER, participant_file.filename)
        participant_file.save(participant_filepath)
        filepaths_to_delete.append(participant_filepath)
        
        course_info = extract_participant_info(participant_filepath, client)
        if not course_info:
            return jsonify({"error": "Could not extract information from participant list PDF"}), 400
        
        print(f"  Found course: {course_info.get('course_title')}")
        print(f"  Companies: {course_info.get('companies')}")
        
        # Get list of valid participant names for AI matching
        valid_names = list(course_info.get('name_to_company', {}).keys())
        valid_names_str = '\n'.join(f"- {name}" for name in valid_names) if valid_names else "No participant list available"
        
        # ========================================
        # Step 2: Process feedback forms
        # ========================================
        print("Step 2: Processing feedback forms...")
        
        feedback_prompt = f"""
Analyze the provided image(s) of feedback forms. For each participant's feedback, extract the information and structure it as a JSON object. Return a JSON array where each object represents a participant.

IMPORTANT: The following is the official list of participant names from the registration. If the name on the feedback form appears to be a shortened version, nickname, or abbreviation of one of these names, please use the FULL official name from this list:

{valid_names_str}

For example:
- If someone writes "Farah" and the list has "Nur Farah Nadhira Binti Ishak", use "Nur Farah Nadhira Binti Ishak"
- If someone writes "Ahmad" and the list has "Ahmad Nuqman Bin Murshidi", use "Ahmad Nuqman Bin Murshidi"

The JSON object for each participant should have the following keys:
- "No"
- "Name": (Use the full official name from the participant list above if possible)
- "Email_address"
- "Mobile_No"
- "The_contents_were_clear_and_easy_to_understand": (Rate 1-5)
- "The_course_objectives_were_successfully_achieved": (Rate 1-5)
- "The_course_material_were_enough_and_helpful": (Rate 1-5)
- "The_class_environment_enabled_me_to_learn": (Rate 1-5)
- "My_learning_was_enhanced_by_the_knowledge": (Rate 1-5)
- "I_was_well_engaged_during_the_session": (Rate 1-5)
- "The_course_exposed_me_to_new_knowledge": (Rate 1-5)
- "I_understand_how_to_apply_what_I_learned": (Rate 1-5)
- "The_duration_of_the_course_was_just_right": (Rate 1-5)
- "I_would_recommend_this_course_to_my_colleagues": (Rate 1-5)
- "What_did_you_like_most_about_the_course"
- "If_you_could_change_one_thing_about_this_course_what_would_it_be"
- "Additional_comments_or_suggestions"
- "What_other_courses_would_you_like_to_attend_in_the_future"

For the rating questions, please provide a number from 1 to 5. If a field is empty, use an empty string "". Ensure the output is a valid JSON array.
"""

        with ThreadPoolExecutor() as executor:
            futures = []
            for i, file in enumerate(feedback_files):
                if not (file and allowed_file(file.filename)):
                    continue

                print(f"  Processing feedback file {i+1}/{len(feedback_files)}: {file.filename}")

                filepath = os.path.join(UPLOAD_FOLDER, file.filename)
                file.save(filepath)
                filepaths_to_delete.append(filepath)

                images = []
                file_extension = file.filename.rsplit('.', 1)[1].lower()
                if file_extension == 'pdf':
                    images.extend(convert_from_path(filepath))
                else:
                    images.append(Image.open(filepath))

                if not images:
                    continue

                for j, image in enumerate(images):
                    future = executor.submit(process_feedback_image, image, client, feedback_prompt, file.filename, j + 1, len(images))
                    futures.append(future)

            for future in futures:
                data = future.result()
                if data:
                    if isinstance(data, list):
                        all_feedback_data.extend(data)
                    elif isinstance(data, dict):
                        all_feedback_data.append(data)

        if not all_feedback_data:
            return jsonify({"error": "No feedback data could be extracted from the files."}), 400
        
        print(f"  Extracted {len(all_feedback_data)} feedback entries")
        
        # ========================================
        # Step 3: Match feedback to companies
        # ========================================
        print("Step 3: Matching feedback to companies...")
        all_feedback_data = match_feedback_to_company(all_feedback_data, course_info.get('name_to_company', {}))
        
        # ========================================
        # Step 4: Generate Excel file with course info
        # ========================================
        print("Step 4: Generating Excel file...")
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            # Sheet 1: Course Info
            course_df = pd.DataFrame([{
                'Course_Title': course_info.get('course_title', ''),
                'Trainer': course_info.get('trainer', ''),
                'Date': course_info.get('date', ''),
                'Time': course_info.get('time', ''),
                'Venue': course_info.get('venue', '')
            }])
            course_df.to_excel(writer, sheet_name='Course_Info', index=False)
            
            # Sheet 2: Feedback Data
            feedback_df = pd.DataFrame(all_feedback_data)
            feedback_df.to_excel(writer, sheet_name='Feedback_Data', index=False)
        
        output.seek(0)
        
        # Format filename
        course_title_safe = sanitize_filename(course_info.get('course_title', 'Course'))
        date_safe = sanitize_filename(course_info.get('date', ''))
        excel_filename = f"Compiled_Feedback_{course_title_safe}_{date_safe}.xlsx"
        
        print(f"Done! Excel file ready for verification.")
        
        return send_file(
            output,
            as_attachment=True,
            download_name=excel_filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500
    finally:
        # Cleanup temporary files
        for path in filepaths_to_delete:
            if os.path.exists(path):
                os.remove(path)


@cursive_reader_bp.route('/generate_docs', methods=['POST'])
def generate_docs():
    """Step 2: Generate Word documents from verified Excel file."""
    
    if 'excel_file' not in request.files:
        return jsonify({"error": "No Excel file uploaded"}), 400
    
    excel_file = request.files.get('excel_file')
    
    if not excel_file or excel_file.filename == '':
        return jsonify({"error": "No Excel file selected"}), 400
    
    temp_output_dir = os.path.join(UPLOAD_FOLDER, 'temp_output')
    os.makedirs(temp_output_dir, exist_ok=True)
    filepaths_to_delete = []
    
    try:
        # Save and read Excel file
        excel_filepath = os.path.join(UPLOAD_FOLDER, excel_file.filename)
        excel_file.save(excel_filepath)
        filepaths_to_delete.append(excel_filepath)
        
        # Read both sheets
        print("Reading Excel file...")
        course_df = pd.read_excel(excel_filepath, sheet_name='Course_Info')
        feedback_df = pd.read_excel(excel_filepath, sheet_name='Feedback_Data')
        
        # Helper to handle NaN values
        def safe_str(val):
            if pd.isna(val) or str(val).lower() == 'nan':
                return ''
            return str(val)
        
        # Extract course info
        course_info = {
            'course_title': safe_str(course_df['Course_Title'].iloc[0]) if 'Course_Title' in course_df.columns else '',
            'trainer': safe_str(course_df['Trainer'].iloc[0]) if 'Trainer' in course_df.columns else '',
            'date': safe_str(course_df['Date'].iloc[0]) if 'Date' in course_df.columns else '',
            'time': safe_str(course_df['Time'].iloc[0]) if 'Time' in course_df.columns else '',
            'venue': safe_str(course_df['Venue'].iloc[0]) if 'Venue' in course_df.columns else ''
        }
        
        # Convert feedback to list of dicts
        all_feedback_data = feedback_df.to_dict('records')
        
        print(f"  Course: {course_info.get('course_title')}")
        print(f"  Participants: {len(all_feedback_data)}")
        
        # ========================================
        # Generate Word documents
        # ========================================
        print("Generating Word documents...")
        
        # Use default template
        template_path = DEFAULT_TEMPLATE_PATH
        if not os.path.exists(template_path):
            return jsonify({"error": "Default Word template not found."}), 400
        
        # Format course title for filename
        course_title_safe = sanitize_filename(course_info.get('course_title', 'Course'))
        date_safe = sanitize_filename(course_info.get('date', ''))
        
        generated_docs = []
        
        # Generate overall "Public Training" document
        print("  Generating overall Public Training document...")
        overall_tallies = tally_ratings(all_feedback_data)
        overall_text = compile_text_responses(all_feedback_data)
        overall_filename = f"EvaluationSummary_PublicTraining_{course_title_safe}_{date_safe}.docx"
        overall_path = os.path.join(temp_output_dir, overall_filename)
        
        if generate_word_document(template_path, overall_path, course_info, overall_tallies, overall_text, "Public Training"):
            generated_docs.append(overall_filename)
        
        # Generate per-company documents
        unique_companies = set(entry.get('Company', 'Unknown') for entry in all_feedback_data)
        for company in unique_companies:
            if company and company != 'Unknown' and str(company).lower() != 'nan':
                print(f"  Generating document for company: {company}")
                company_tallies = tally_ratings(all_feedback_data, company_filter=company)
                company_text = compile_text_responses(all_feedback_data, company_filter=company)
                company_safe = sanitize_filename(str(company))
                company_filename = f"EvaluationSummary_{company_safe}_{course_title_safe}_{date_safe}.docx"
                company_path = os.path.join(temp_output_dir, company_filename)
                
                if generate_word_document(template_path, company_path, course_info, company_tallies, company_text, str(company)):
                    generated_docs.append(company_filename)
        
        # ========================================
        # Create ZIP file
        # ========================================
        print("Creating ZIP file...")
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            # Add all Word documents
            for doc_name in generated_docs:
                doc_path = os.path.join(temp_output_dir, doc_name)
                if os.path.exists(doc_path):
                    zip_file.write(doc_path, doc_name)
        
        zip_buffer.seek(0)
        
        print(f"Done! Generated {len(generated_docs)} Word documents")
        
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        return send_file(
            zip_buffer,
            as_attachment=True,
            download_name=f"{timestamp}.zip",
            mimetype='application/zip'
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500
    finally:
        # Cleanup temporary files
        for path in filepaths_to_delete:
            if os.path.exists(path):
                os.remove(path)
        if os.path.exists(temp_output_dir):
            shutil.rmtree(temp_output_dir)

