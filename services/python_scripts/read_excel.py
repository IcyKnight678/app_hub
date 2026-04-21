import pandas as pd

def read_excel_data(excel_file_path: str):
    """
    Reads data from an Excel file into a pandas DataFrame.

    Args:
        excel_file_path: The path to the Excel file.

    Returns:
        A pandas DataFrame containing the data from the Excel file.
        Returns None if an error occurs.
    """
    try:
        df = pd.read_excel(excel_file_path)
        return df
    except FileNotFoundError:
        print(f"Error: File not found at {excel_file_path}")
        return None
    except Exception as e:
        print(f"An error occurred while reading the Excel file: {e}")
        return None

if __name__ == '__main__':
    # Example usage when run as a script
    excel_file = 'word_template/JD14 excel.xlsx'
    df = read_excel_data(excel_file)
    if df is not None:
        print("Column Names:")
        print(df.columns.tolist())
        print("\nFirst 5 rows:")
        print(df.head().to_markdown(index=False))
