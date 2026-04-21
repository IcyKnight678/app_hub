import os
import shutil
import uuid

def create_directory(path: str):
    """Creates a directory if it doesn't exist."""
    os.makedirs(path, exist_ok=True)

def clean_directory(path: str):
    """Removes and recreates a directory, effectively cleaning it."""
    if os.path.exists(path):
        shutil.rmtree(path)
    os.makedirs(path, exist_ok=True)

def save_uploaded_file(upload_dir: str, file_content, filename: str) -> str:
    """Saves an uploaded file to the specified directory with a unique name."""
    create_directory(upload_dir)
    # Use a unique filename to avoid conflicts, but keep original extension
    unique_filename = f"{uuid.uuid4()}_{filename}"
    file_path = os.path.join(upload_dir, unique_filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file_content, buffer)
    return file_path

def delete_file(file_path: str):
    """Deletes a file if it exists."""
    if os.path.exists(file_path):
        os.remove(file_path)

def get_latest_file(directory: str, extension: str = None) -> str | None:
    """
    Gets the path of the most recently modified file in a directory,
    optionally filtered by extension.
    """
    files = [os.path.join(directory, f) for f in os.listdir(directory)]
    if extension:
        files = [f for f in files if f.endswith(extension)]
    
    if not files:
        return None
    
    # Sort by modification time (most recent first)
    files.sort(key=os.path.getmtime, reverse=True)
    return files[0]
