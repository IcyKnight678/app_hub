import pandas as pd
import sys

excel_file_path = sys.argv[1]

try:
    df = pd.read_excel(excel_file_path)
    print("Column names:")
    for col in df.columns:
        print(col)
except FileNotFoundError:
    print(f"Error: Excel file not found at {excel_file_path}")
except Exception as e:
    print(f"An error occurred: {e}")
