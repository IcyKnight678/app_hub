import logging
import os
import zipfile
from fastapi import FastAPI, File, UploadFile, HTTPException, APIRouter
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTasks # Import BackgroundTasks

from python_scripts.generate_docs import generate_documents_from_excel
from python_scripts.generate_training_docs import generate_t3_documents
from python_scripts.name_editor import process_excel_for_names # Import the new function
from utils import file_manager
import config

# Configure logging
logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper()),
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[
                        logging.FileHandler(config.LOG_FILE_PATH),
                        logging.StreamHandler()
                    ])
logger = logging.getLogger(__name__)

app = FastAPI()

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# --- JD14 Specific ---
# Ensure directories exist
file_manager.create_directory(config.JD14_UPLOAD_DIRECTORY)
file_manager.create_directory(config.JD14_GENERATED_DOCS_DIRECTORY)

@app.get("/", response_class=HTMLResponse)
async def read_root():
    logger.info("Serving index.html")
    with open("static/index.html", "r") as f:
        return HTMLResponse(content=f.read())

@app.post("/upload/")
async def upload_excel_file(file: UploadFile = File(...)):
    logger.info(f"Received upload request for JD14 file: {file.filename}")
    # Clean up previous uploaded files before processing new request
    file_manager.clean_directory(config.JD14_UPLOAD_DIRECTORY)

    try:
        file_path = file_manager.save_uploaded_file(config.JD14_UPLOAD_DIRECTORY, file.file, file.filename)
        logger.info(f"File '{file.filename}' saved to {file_path}")
        return {"filename": os.path.basename(file_path)} # Return the unique filename
    except Exception as e:
        logger.error(f"Failed to upload file {file.filename}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload file: {e}")

@app.post("/remove/")
async def remove_excel_file():
    logger.info("Received remove request for JD14 file.")
    uploaded_file_path = file_manager.get_latest_file(config.JD14_UPLOAD_DIRECTORY)
    
    if not uploaded_file_path:
        logger.warning("No JD14 file found to remove.")
        raise HTTPException(status_code=404, detail="No file uploaded")
    
    try:
        file_manager.delete_file(uploaded_file_path)
        logger.info(f"File '{os.path.basename(uploaded_file_path)}' removed.")
        return {"message": "File removed"}
    except Exception as e:
        logger.error(f"Failed to remove file {uploaded_file_path}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to remove file: {e}")

@app.post("/generate/")
async def generate_documents():
    logger.info("Received generate request for JD14 documents.")
    uploaded_file_path = file_manager.get_latest_file(config.JD14_UPLOAD_DIRECTORY)

    if not uploaded_file_path:
        logger.warning("No JD14 Excel file found for generation.")
        raise HTTPException(status_code=404, detail="No Excel file uploaded for JD14 document generation.")
    
    # Clear previous generated documents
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
            raise HTTPException(status_code=500, detail="Document generation failed: No documents were created.")

        # Create zip file
        with zipfile.ZipFile(config.JD14_ZIP_FILE_PATH, 'w') as zipf:
            for file_path in generated_files:
                zipf.write(file_path, os.path.basename(file_path))
                file_manager.delete_file(file_path) # Clean up individual generated files
        logger.info(f"JD14 documents zipped to {config.JD14_ZIP_FILE_PATH} and individual files cleaned up.")

        return {"message": "Documents generated and zipped"}
    except Exception as e:
        logger.error(f"JD14 Document generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Document generation failed: {e}")

@app.get("/download/")
async def download_documents(background_tasks: BackgroundTasks):
    logger.info("Received download request for JD14 documents.")
    if not os.path.exists(config.JD14_ZIP_FILE_PATH):
        logger.warning("JD14 zip file not found for download.")
        raise HTTPException(status_code=404, detail="No documents generated yet")
    
    response = FileResponse(
        config.JD14_ZIP_FILE_PATH, 
        media_type="application/zip", 
        filename=os.path.basename(config.JD14_ZIP_FILE_PATH)
    )
    background_tasks.add_task(file_manager.delete_file, config.JD14_ZIP_FILE_PATH)
    logger.info(f"JD14 zip file '{config.JD14_ZIP_FILE_PATH}' sent for download and scheduled for deletion.")
    return response

# --- T3 Specific ---
t3_router = APIRouter(prefix="/t3")

# Ensure temporary directories exist
file_manager.create_directory(config.T3_UPLOAD_TEMP_DIR)
file_manager.create_directory(config.T3_GENERATED_TEMP_DIR)

@t3_router.post("/generate_upload/")
async def upload_t3_excel_file(file: UploadFile = File(...)):
    logger.info(f"Received upload request for T3 file: {file.filename}")
    # Clean up previous uploads and any previously checked files
    file_manager.clean_directory(config.T3_UPLOAD_TEMP_DIR) 

    try:
        file_path = file_manager.save_uploaded_file(config.T3_UPLOAD_TEMP_DIR, file.file, file.filename)
        logger.info(f"T3 file '{file.filename}' saved to {file_path}")
        return {"filename": os.path.basename(file_path)} # Return the unique filename
    except Exception as e:
        logger.error(f"Failed to upload T3 file {file.filename}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload T3 file: {e}")

@t3_router.post("/check_file/")
async def check_t3_excel_file(request: dict):
    uploaded_filename = request.get("filename")
    if not uploaded_filename:
        raise HTTPException(status_code=400, detail="Uploaded filename not provided for T3 check.")

    logger.info(f"Received check request for T3 file: {uploaded_filename}")
    input_excel_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, uploaded_filename)

    if not os.path.exists(input_excel_path):
        logger.warning(f"T3 Excel file '{uploaded_filename}' not found for checking.")
        raise HTTPException(status_code=404, detail="T3 Excel file not found for checking.")

    # Define output path for the checked file
    name, ext = os.path.splitext(uploaded_filename)
    checked_filename = f"{name}_checked{ext}"
    output_excel_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, checked_filename)

    try:
        # Call the name_editor script
        await process_excel_for_names(input_excel_path, output_excel_path)
        logger.info(f"T3 file '{uploaded_filename}' checked and saved to '{checked_filename}'.")
        return {"filename": checked_filename}
    except Exception as e:
        logger.error(f"Failed to check T3 file {uploaded_filename}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to check T3 file: {e}")

@t3_router.post("/remove_upload/")
async def remove_t3_excel_file(request: dict):
    filename_to_remove = request.get("filename")
    if not filename_to_remove:
        raise HTTPException(status_code=400, detail="Filename not provided for removal.")

    logger.info(f"Received remove request for T3 file: {filename_to_remove}")
    original_file_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, filename_to_remove)
    
    # Also try to remove the corresponding checked file if it exists
    name, ext = os.path.splitext(filename_to_remove)
    checked_filename = f"{name}_checked{ext}"
    checked_file_path = os.path.join(config.T3_UPLOAD_TEMP_DIR, checked_filename)

    try:
        if os.path.exists(original_file_path):
            file_manager.delete_file(original_file_path)
            logger.info(f"T3 original file '{filename_to_remove}' removed.")
        
        if os.path.exists(checked_file_path):
            file_manager.delete_file(checked_file_path)
            logger.info(f"T3 checked file '{checked_filename}' removed.")
            
        if not os.path.exists(original_file_path) and not os.path.exists(checked_file_path):
            return {"message": "File(s) removed or not found"}
        else:
            raise Exception("Failed to remove all associated files.")

    except Exception as e:
        logger.error(f"Failed to remove T3 file(s) associated with {filename_to_remove}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to remove T3 file(s): {e}")

@t3_router.post("/generate/")
async def generate_t3_documents_endpoint(request: dict):
    filename_to_use = request.get("filename") # This could be original or checked filename
    if not filename_to_use:
        raise HTTPException(status_code=400, detail="Filename not provided for T3 generation.")

    logger.info(f"Received generate request for T3 documents using file: {filename_to_use}")
    excel_file_path_for_generation = os.path.join(config.T3_UPLOAD_TEMP_DIR, filename_to_use)

    if not os.path.exists(excel_file_path_for_generation):
        logger.warning(f"T3 Excel file '{filename_to_use}' not found for generation.")
        raise HTTPException(status_code=404, detail="T3 Excel file not found for document generation.")
    
    file_manager.clean_directory(config.T3_GENERATED_TEMP_DIR) # Clear previous generated documents

    try:
        generated_files = generate_t3_documents(
            excel_file_path_for_generation, 
            config.T3_TEMPLATE_FILE_PATH, 
            config.T3_GENERATED_TEMP_DIR
        )
        logger.info(f"Generated {len(generated_files)} T3 documents.")

        if not generated_files:
            logger.error("T3 Document generation failed: No files generated.")
            raise HTTPException(status_code=500, detail="T3 Document generation failed: No documents were created.")

        # Create zip file
        zip_file_path = os.path.join(config.T3_GENERATED_TEMP_DIR, config.T3_ZIP_FILE_NAME)
        with zipfile.ZipFile(zip_file_path, 'w') as zipf:
            for file_path in generated_files:
                if os.path.exists(file_path):
                    zipf.write(file_path, os.path.basename(file_path))
                    file_manager.delete_file(file_path) # Clean up individual generated files
                else:
                    logger.warning(f"Skipping missing file during zipping: {file_path}")
        logger.info(f"T3 documents zipped to {zip_file_path} and individual files cleaned up.")

        # Clean up the temporary uploaded excel file after generation
        # Only delete the file that was actually used for generation
        file_manager.delete_file(excel_file_path_for_generation)
        logger.info(f"Temporary T3 Excel file '{os.path.basename(excel_file_path_for_generation)}' removed after generation.")

        return {"message": "T3 documents generated and zipped", "zip_filename": config.T3_ZIP_FILE_NAME}
    except Exception as e:
        logger.error(f"T3 Document generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"T3 Document generation failed: {e}")

@t3_router.get("/download/{zip_filename}")
async def download_t3_documents(zip_filename: str, background_tasks: BackgroundTasks):
    logger.info(f"Received download request for T3 zip file: {zip_filename}")
    zip_file_path = os.path.join(config.T3_GENERATED_TEMP_DIR, zip_filename)
    if not os.path.exists(zip_file_path):
        logger.warning(f"T3 zip file '{zip_filename}' not found for download.")
        raise HTTPException(status_code=404, detail="T3 Generated documents not found")
    
    response = FileResponse(zip_file_path, media_type="application/zip", filename=zip_filename)
    background_tasks.add_task(file_manager.delete_file, zip_file_path)
    logger.info(f"T3 zip file '{zip_file_path}' sent for download and scheduled for deletion.")
    return response

app.include_router(t3_router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=6273)
