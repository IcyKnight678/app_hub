import os

# Base directory for templates
WORD_TEMPLATE_DIR = "word_template"

# JD14 Specific Configurations
JD14_UPLOAD_DIRECTORY = "uploaded_files"
JD14_GENERATED_DOCS_DIRECTORY = os.path.join(WORD_TEMPLATE_DIR, "Generated Documents")
JD14_ZIP_FILE_PATH = "generated_documents.zip"
JD14_TEMPLATE_FILE_NAME = "JD14_Company.docx"
JD14_TEMPLATE_FILE_PATH = os.path.join(WORD_TEMPLATE_DIR, JD14_TEMPLATE_FILE_NAME)

# T3 Specific Configurations
T3_UPLOAD_TEMP_DIR = "t3_uploaded_temp"
T3_GENERATED_TEMP_DIR = "t3_generated_temp"
T3_ZIP_FILE_NAME = "t3_generated_documents.zip"
T3_TEMPLATE_FILE_NAME = "T3_Company.docx"
T3_TEMPLATE_FILE_PATH = os.path.join(WORD_TEMPLATE_DIR, T3_TEMPLATE_FILE_NAME)

# Logging Configuration
LOG_FILE_PATH = "app.log"
LOG_LEVEL = "INFO" # DEBUG, INFO, WARNING, ERROR, CRITICAL
