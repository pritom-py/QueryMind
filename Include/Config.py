from dotenv import load_dotenv
import os

GEMINI_MODEL = "gemini-2.0-flash"

DATA_FOLDER = "Sample CVs\\"
OUTPUT_FOLDER = "Output\\"
PROMPT_FILE = "prompt.yml"

def InitialiseAPI():
    load_dotenv()  # Load variables from .env
    api_key = os.getenv("GEMINI_API_KEY")
    
    if not api_key:
        raise ValueError("Missing Gemini API key. Please check your .env file.")
    return api_key
