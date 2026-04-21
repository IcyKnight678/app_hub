import logging
import os
import zipfile
from flask import Blueprint, request, jsonify, send_file, render_template
from werkzeug.utils import secure_filename
from services.python_scripts.generate_docs import generate_documents_from_excel
from services.python_scripts.generate_training_docs import generate_t3_documents
from services.python_scripts.name_editor import process_excel_for_names
from services.utils import file_manager
from services import config

hrdc_bp = Blueprint('hrdc', __name__,
                    template_folder='templates',
                    static_folder='../static/hrdc')

# Configure logging
logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper()),
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[
                        logging.FileHandler(config.LOG_FILE_PATH),
                        logging.StreamHandler()
                    ])
logger = logging.getLogger(__name__)

# --- JD14 Specific ---
# Ensure directories exist
file_manager.create_directory(config.JD14_UPLOAD_DIRECTORY)
file_manager.create_directory(config.JD14_GENERATED_DOCS_DIRECTORY)

@hrdc_bp.route('/')
def index():
    return render_template('hrdc/index.html')

@hrdc_bp.route('/upload', methods=['POST'])
def upload_excel_file():
    logger.info(f"Received upload request for JD14 file")
    file_manager.clean_directory(config.JD14_UPLOAD_DIRECTORY)

    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    
    file = request.files['file']

    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    try:
        filename = secure_filename(file.filename)
        file_path = os.path.join(config.JD14_UPLOAD_DIRECTORY, filename)
        file.save(file_path)
        logger.info(f"File '{filename}' saved to {file_path}")
        return jsonify({"filename": filename})
    except Exception as e:
        logger.error(f"Failed to upload file {file.filename}: {e}")
        return jsonify({"error": f"Failed to upload file: {e}"}), 500

@hrdc_bp.route('/generate', methods=['POST'])
def generate_documents_route():
    logger.info("Received generate request for JD14 documents.")
    uploaded_file_path = file_manager.get_latest_file(config.JD14_UPLOAD_DIRECTORY)

    if not uploaded_file_path:
        logger.warning("No JD14 Excel file found for generation.")
        return jsonify({"error": "No Excel file uploaded for JD14 document generation."}), 404
    
    file_manager.clean_directory(config.JD14_GENERATED_DOCS_DIRECTORY)
    
    try:
        generated_files = generate_documents_from_excel(
            uploaded_file_path, 
            config.JD14_TEMPLATE_FILE_PATH, 
            config.JD14_GENERATED_DOCS_DIRECTORY
        )
        logger.info(f"Generated {len(generated_files)} JD14 documents.")

        if not generated_files:
            logger.error("JD14 Document generation failed: No files generated.")
            return jsonify({"error": "Document generation failed: No documents were created."}), 500

        with zipfile.ZipFile(config.JD14_ZIP_FILE_PATH, 'w') as zipf:
            for file_path in generated_files:
                zipf.write(file_path, os.path.basename(file_path))
                file_manager.delete_file(file_path)
        logger.info(f"JD14 documents zipped to {config.JD14_ZIP_FILE_PATH} and individual files cleaned up.")

        return jsonify({"message": "Documents generated and zipped"})
    except Exception as e:
        logger.error(f"JD14 Document generation failed: {e}", exc_info=True)
        return jsonify({"error": f"Document generation failed: {e}"}), 500

@hrdc_bp.route('/download')
def download_documents_route():
    logger.info("Received download request for JD14 documents.")
    if not os.path.exists(config.JD14_ZIP_FILE_PATH):
        logger.warning("JD14 zip file not found for download.")
        return jsonify({"error": "No documents generated yet"}), 404
    
    return send_file(config.JD14_ZIP_FILE_PATH, as_attachment=True)

# --- T3 Specific ---
file_manager.create_directory(config.T3_UPLOAD_TEMP_DIR)
file_manager.create_directory(config.T3_GENERATED_TEMP_DIR)

@hrdc_bp.route('/t3/generate_upload', methods=['POST'])
def upload_t3_excel_file():
    logger.info(f"Received upload request for T3 file")
    file_manager.clean_directory(config.T3_UPLOAD_TEMP_DIR) 

    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    
    file = request.files['file']

    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    try:
        filename = secure_filename(file.filename)
        file_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, filename)
        file.save(file_path)
        logger.info(f"T3 file '{filename}' saved to {file_path}")
        return jsonify({"filename": filename})
    except Exception as e:
        logger.error(f"Failed to upload T3 file {file.filename}: {e}")
        return jsonify({"error": f"Failed to upload T3 file: {e}"}), 500

@hrdc_bp.route('/t3/check_file', methods=['POST'])
async def check_t3_excel_file():
    data = request.get_json()
    uploaded_filename = data.get("filename")
    if not uploaded_filename:
        return jsonify({"error": "Uploaded filename not provided for T3 check."}), 400

    logger.info(f"Received check request for T3 file: {uploaded_filename}")
    input_excel_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, uploaded_filename)

    if not os.path.exists(input_excel_path):
        logger.warning(f"T3 Excel file '{uploaded_filename}' not found for checking.")
        return jsonify({"error": "T3 Excel file not found for checking."}), 404

    name, ext = os.path.splitext(uploaded_filename)
    checked_filename = f"{name}_checked{ext}"
    output_excel_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, checked_filename)

    try:
        await process_excel_for_names(input_excel_path, output_excel_path)
        logger.info(f"T3 file '{uploaded_filename}' checked and saved to '{checked_filename}'.")
        return jsonify({"filename": checked_filename})
    except Exception as e:
        logger.error(f"Failed to check T3 file {uploaded_filename}: {e}", exc_info=True)
        return jsonify({"error": f"Failed to check T3 file: {e}"}), 500

@hrdc_bp.route('/t3/generate', methods=['POST'])
def generate_t3_documents_endpoint():
    data = request.get_json()
    filename_to_use = data.get("filename")
    if not filename_to_use:
        return jsonify({"error": "Filename not provided for T3 generation."}), 400

    logger.info(f"Received generate request for T3 documents using file: {filename_to_use}")
    excel_file_path_for_generation = os.path.join(config.T3_UPLOAD_TEMP_DIR, filename_to_use)

    if not os.path.exists(excel_file_path_for_generation):
        logger.warning(f"T3 Excel file '{filename_to_use}' not found for generation.")
        return jsonify({"error": "T3 Excel file not found for document generation."}), 404
    
    file_manager.clean_directory(config.T3_GENERATED_TEMP_DIR)

    try:
        generated_files = generate_t3_documents(
            excel_file_path_for_generation, 
            config.T3_TEMPLATE_FILE_PATH, 
            config.T3_GENERATED_TEMP_DIR
        )
        logger.info(f"Generated {len(generated_files)} T3 documents.")

        if not generated_files:
            logger.error("T3 Document generation failed: No files generated.")
            return jsonify({"error": "T3 Document generation failed: No documents were created."}), 500

        zip_file_path = os.path.join(config.T3_GENERATED_TEMP_DIR, config.T3_ZIP_FILE_NAME)
        with zipfile.ZipFile(zip_file_path, 'w') as zipf:
            for file_path in generated_files:
                if os.path.exists(file_path):
                    zipf.write(file_path, os.path.basename(file_path))
                    file_manager.delete_file(file_path)
                else:
                    logger.warning(f"Skipping missing file during zipping: {file_path}")
        logger.info(f"T3 documents zipped to {zip_file_path} and individual files cleaned up.")

        file_manager.delete_file(excel_file_path_for_generation)
        logger.info(f"Temporary T3 Excel file '{os.path.basename(excel_file_path_for_generation)}' removed after generation.")

        return jsonify({"message": "T3 documents generated and zipped", "zip_filename": config.T3_ZIP_FILE_NAME})
    except Exception as e:
        logger.error(f"T3 Document generation failed: {e}", exc_info=True)
        return jsonify({"error": f"T3 Document generation failed: {e}"}), 500

@hrdc_bp.route('/t3/download/<zip_filename>')
def download_t3_documents(zip_filename):
    logger.info(f"Received download request for T3 zip file: {zip_filename}")
    zip_file_path = os.path.join(config.T3_GENERATED_TEMP_DIR, zip_filename)
    if not os.path.exists(zip_file_path):
        logger.warning(f"T3 zip file '{zip_filename}' not found for download.")
        return jsonify({"error": "T3 Generated documents not found"}), 404
    
    return send_file(zip_file_path, as_attachment=True)
