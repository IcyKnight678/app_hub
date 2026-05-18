from flask import Flask, request, render_template, jsonify, send_file
import os
from openai import OpenAI
from dotenv import load_dotenv
from PIL import Image
from pdf2image import convert_from_path
import io
import pandas as pd
import json
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# Ensure the upload folder exists
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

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

@app.route('/')
def index():
    return render_template('index.html')

def process_image(image, client, prompt, file_filename, page_num, total_pages):
    try:
        print(f"  Processing page {page_num}/{total_pages} for file {file_filename}")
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

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'files[]' not in request.files:
        return jsonify({"error": "No file part"}), 400
    
    files = request.files.getlist('files[]')
    
    if not files or all(f.filename == '' for f in files):
        return jsonify({"error": "No selected file"}), 400

    all_data = []
    filepaths_to_delete = []
    
    try:
        client = get_openrouter_client()
        prompt = """
Analyze the provided image(s) of feedback forms. For each participant's feedback, extract the information and structure it as a JSON object. Return a JSON array where each object represents a participant.

The JSON object for each participant should have the following keys:
- "No"
- "Name"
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

For the rating questions, please provide a number from 1 to 5. If a field is empty, use an empty string "". Ensure the output is a valid JSON array.
"""

        with ThreadPoolExecutor() as executor:
            futures = []
            for i, file in enumerate(files):
                if not (file and allowed_file(file.filename)):
                    continue

                print(f"Processing file {i+1}/{len(files)}: {file.filename}")

                filepath = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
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
                    future = executor.submit(process_image, image, client, prompt, file.filename, j + 1, len(images))
                    futures.append(future)

            for future in futures:
                data = future.result()
                if data:
                    if isinstance(data, list):
                        all_data.extend(data)
                    elif isinstance(data, dict):
                        all_data.append(data)

        if not all_data:
            return jsonify({"error": "No data could be extracted from the files."}), 400

        df = pd.DataFrame(all_data)
        
        output = io.BytesIO()
        df.to_excel(output, index=False)
        output.seek(0)
        
        excel_filename = "Compiled_Feedback.xlsx"

        return send_file(
            output,
            as_attachment=True,
            download_name=excel_filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        for path in filepaths_to_delete:
            if os.path.exists(path):
                os.remove(path)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=7912, debug=True)
