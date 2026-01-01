from typing import Tuple
import os, json, re, concurrent.futures
import pandas as pd
import time
import sys
import google.generativeai as genai

from Include import Config
import Include.Filestream as fs

# Configurations and constants
OUTPUT_FILE = Config.OUTPUT_FOLDER + "tokens.json"
OUTPUT_EXCEL = "Resume_Classification.xlsx"

SOURCE_FOLDER = r"\\server\MSL-DATA\PROJECTS"
DESTINATION_FOLDER = r"Z:\QueryMind CVs\BIDDING"

LOG_FILE = "processed_files.txt"
SKIPPED_FILE = "skippedfiles.txt"
BATCH_SIZE = 5000

# Initialize Gemini model
genai.configure(api_key=Config.InitialiseAPI())
model = genai.GenerativeModel(Config.GEMINI_MODEL)

def load_processed_files():
    """Load the set of processed file paths from the log file."""
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            try:
                return set(json.load(f))
            except json.JSONDecodeError:
                return set()
    return set()

def save_processed_files(processed_files):
    """Save the set of processed file paths to the log file."""
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(list(processed_files), f, ensure_ascii=False, indent=2)
    print(f"Processed files log saved with {len(processed_files)} entries.", flush=True)

def load_skipped_files():
    """Load the set of skipped file paths from the skipped files log."""
    if os.path.exists(SKIPPED_FILE):
        with open(SKIPPED_FILE, "r", encoding="utf-8") as f:
            try:
                return set(json.load(f))
            except json.JSONDecodeError:
                return set()
    return set()

def save_skipped_files(skipped_files):
    """Save the set of skipped file paths to the skipped files log."""
    with open(SKIPPED_FILE, "w", encoding="utf-8") as f:
        json.dump(list(skipped_files), f, ensure_ascii=False, indent=2)
    print(f"Skipped files log saved with {len(skipped_files)} entries.", flush=True)

def Tokenize_Data(data: str, max_chars: int = 6000) -> str:
    """Truncate data to max_chars for Gemini API."""
    return data[:max_chars]

# Gemini-specific exception handling
try:
    from google.api_core import exceptions as google_exceptions
    RateLimitError = google_exceptions.ResourceExhausted
    APIError = google_exceptions.GoogleAPIError
except ImportError:
    RateLimitError = Exception
    APIError = Exception

def AI_Extract_Data(prompt: str) -> str:
    max_retries = 5
    retry_delay = 2

    # system_instruction = (
    #     "You are an expert in document classification. "
    #     "Your task is to determine if the given document is a resume (CV). "
    #     "If it contains clear resume features like (name, contact, work history, career objective, employer, position, "
    #     "education, qualifications, date of birth, country of citizenship, employment record, skills), respond 'Yes'. "
    #     "If unsure, respond 'No'. "
    #     "Only answer 'Yes' or 'No', nothing else."
    # )
    system_instruction = """
        You are an expert HR recruiter in Bangladesh.
Your task is to decide whether the supplied text is a RESUME (CV).

IGNORE THE FILE NAME COMPLETELY.

A RESUME contains **any 3** of the following signals:
1. Full candidate name at the top (e.g. Md. Abdul Karim, মোঃ আব্দুল করিম)
2. EDUCATION section with degree + university
3. EXPERIENCE / EMPLOYMENT with job title + company + years
4. SKILLS, CONTACT, NATIONALITY, DATE OF BIRTH, etc.

If the text looks like a proposal, ToR, contract, invoice, cover-letter → answer **NO**.

RULES:
- Answer **YES** only when you are sure it is a CV.
- Answer **NO** for everything else.
- Return **exactly** the word YES or NO – nothing else.
        """

    full_prompt = f"{system_instruction}\n\n{prompt}"

    for attempt in range(max_retries):
        try:
            response = model.generate_content(full_prompt)
            return response.text.strip()
        except RateLimitError as e:
            wait_time = retry_delay * (2 ** attempt)
            print(f"Rate limit exceeded. Attempt {attempt+1} of {max_retries}. Retrying in {wait_time} seconds...", flush=True)
            time.sleep(wait_time)
        except APIError as e:
            print(f"Gemini API error: {e}", flush=True)
            break
        except Exception as e:
            print(f"Unexpected error: {e}", flush=True)
            break

    print("Max retries reached. Skipping this request.", flush=True)
    return "Error"

def IsResume_With_Confidence(data: str, ocr: bool = False) -> bool:
    if not data.strip():
        return False
    if ocr:
        prompt = (
            f"Identify whether this is a Resume of a person. Note: The text was extracted using OCR. "
            f"Respond with 'Yes' or 'No' only. If unsure, respond 'Yes'.\n\n{data}"
        )
    else:
        prompt = (
            "You are an expert in document classification. "
            "Your task is to determine if the given document is a resume (CV). "
            "If it contains clear resume features like (name, contact, work history, employer, position, "
            "education, qualifications date of birth, country of citizenship, employment record), respond 'Yes'. "
            "If unsure, respond 'No'. "
            "Only answer 'Yes' or 'No', nothing else.\n\n" + data
        )
    response = AI_Extract_Data(prompt)
    response_clean = response.strip("```").lower()
    return (response_clean == "yes")

def save_results_to_excel(results: list):
    excel_path = os.path.join(os.getcwd(), OUTPUT_EXCEL)
    
    # Backup if exists and not locked
    if os.path.exists(excel_path):
        backup_path = excel_path.replace(".xlsx", f"_backup_{int(time.time())}.xlsx")
        try:
            os.rename(excel_path, backup_path)
            print(f"Backed up previous results to: {os.path.basename(backup_path)}")
        except PermissionError:
            print("Warning: Old Excel file is open. Will overwrite safely.")
        except Exception as e:
            print(f"Backup failed: {e}")

    df = pd.DataFrame(results, columns=["File Name", "Is Resume", "OCR", "Error"])
    try:
        df.to_excel(excel_path, index=False, engine="openpyxl")
        print(f"Results saved to '{OUTPUT_EXCEL}'")
    except Exception as e:
        print(f"Failed to save Excel: {e}")
        # Fallback: save as CSV
        csv_path = excel_path.replace(".xlsx", ".csv")
        df.to_csv(csv_path, index=False)
        print(f"Saved as CSV instead: {csv_path}")
def word_in_filename(word: str, file_lower: str) -> bool:
    pattern = r'(?<![A-Za-z0-9])' + re.escape(word) + r'(?![A-Za-z0-9])'
    return re.search(pattern, file_lower) is not None

def process_file(FileLocation: str) -> Tuple[str, str, str, str]:
    """Process an individual file and return a tuple."""
    error_message = ""
    file = os.path.basename(FileLocation)
    file_lower = file.lower()
    result = None
    ocr_indicator = ""

    yes_words = ["cv", "resume", "curriculum vitae", "c.v"]
    no_words = [
        "proposal", "proposals", "cover letter", "rfp", "notice", "tor", "pds", "agreement",
        "contract", "memorandum", "invoice", "report", "hot", "head_of_terms",
        "statement", "statements", "questionnaire", "association", "pid",
        "declaration of availability", "letter of consent", "letter of commitment", 
        "eoi", "expression of interest", "certificate", "acknowledgement", 
        "terms of reference", "consent letter", "list", "declaration", "certification", 
        "project description", "tors", "letter of submission", "project document", 
        "affidavit", "power of attorney", "schedule", "roi", "loi", "letter of intent", 
        "bidding", "amendment", "addendum", "call for proposals", "call for expression", 
        "call for bids", "appendix", "appendices", "schedule", "policies", "mou", 
        "memorandum of understanding", "memorandum", "moa", "sla", "bill", 
        "bill of quantities", "boq", "receipt", "voucher", "claim", "chalan",
        "timesheet", "invoice", "feasibility", "methodology", "technical proposal", 
        "financial proposal", "concept note", "scope of work", "sow", 
        "technical specification", "presentation", "agenda", "guideline", "manual", 
        "sop", "brochure", "datasheet", "data sheet", "exhibit", "appendix", "minutes",
        "abstract", "cover sheet", "cover page", "title page", "capability statement",
        "table of contents", "availability letter", "letter to", "submitted", "pipeline",
        "loa", "bdu", "cost", "estimate", "extension", "pds", "strength", "cost", "tech",
        "commitment", "letter", "power of attorny", "authorization", "criteria", "trade license",
        "reoi", "img", "e-mail", "sheets", "agreements", "soa", "conflict", "poa", "evaluation",
        "information", "clarification", "confirmation", "certificates", "session", "annexure", "annex",
        "survey", "time sheet", "tender", "tender document", "tender notice", "tender invitation",
        "tender submission", "tender proposal", "tender application", "tender offer", "tender form",
        "remuneration", "form", "bank detail", "bank account", "bank statement", "bank guarantee",
        "bank letter", "bank certificate", "bank reference", "bank confirmation", "bank verification",
        "interview", "performance", "evaluation", "assessment", "review", "feedback",
        "checklist", "assessment"
    ]
    skip_starts = ["~$", "~", "._"]
    allowed_extensions = [".pdf", ".doc", ".docx", ".rtf"]

    if any(file_lower.startswith(prefix) for prefix in skip_starts) or not any(file_lower.endswith(ext) for ext in allowed_extensions):
        result = "Invalid File"
        return file, result, "", error_message

    if any(word in file_lower for word in yes_words):
        result = "YES (FOR SURE)"
        fs.CopyFile(file, os.path.dirname(FileLocation), DESTINATION_FOLDER)
        return file, result, "", error_message
    elif any(word_in_filename(word, file_lower) for word in no_words):
        result = "NO (FOR SURE)"
        return file, result, "", error_message

    data = ""
    used_ocr = False
    if file_lower.endswith(".pdf"):
        data, pdf_err = fs.Extract_Text_From_pdf(FileLocation)
        if data == "__LONG_FILE_NAME_ERROR__":
            error_message = "Long File Name"
            data = ""
        elif pdf_err:
            error_message = pdf_err
        if len(data.strip()) < 50:
            print("This file is trying OCR fallback", flush=True)
            data, ocr_err = fs.Extract_Text_From_PDF_OCR(FileLocation)
            used_ocr = True
            if data == "__LONG_FILE_NAME_ERROR__":
                error_message = "Long File Name"
                data = ""
            elif ocr_err:
                error_message = ocr_err
    elif file_lower.endswith((".doc", ".docx")):
        data, docx_err = fs.Extract_Text_From_DOCX(FileLocation)
        if data == "__LONG_FILE_NAME_ERROR__":
            error_message = "Long File Name"
            data = ""
        elif docx_err:
            error_message = docx_err
    elif file_lower.endswith(".rtf"):
        data, rtf_err = fs.Extract_Text_From_RTF(FileLocation)
        if data == "__LONG_FILE_NAME_ERROR__":
            error_message = "Long File Name"
            data = ""
        elif rtf_err:
            error_message = rtf_err

    tokenized_data = Tokenize_Data(data)
    is_resume = IsResume_With_Confidence(tokenized_data, ocr=used_ocr)
    result = "YES" if is_resume else "NO"

    if used_ocr:
        ocr_indicator = "OCR"
        fs.update_ocr_log(FileLocation)
    if is_resume:
        fs.CopyFile(file, os.path.dirname(FileLocation), DESTINATION_FOLDER)
    return file, result, ocr_indicator, error_message

def get_all_file_paths(folder: str, cache_file: str = "all_files.txt") -> list:
    """
    Retrieve all file paths in the specified folder.
    If a cache file exists, load from it; otherwise, scan the folder and cache the results.
    """
    if os.path.exists(cache_file):
        print(f"Loading file paths from cache: {cache_file}", flush=True)
        with open(cache_file, "r", encoding="utf-8") as f:
            cached_files = [line.strip() for line in f if line.strip()]
        return cached_files
    else:
        print("Cache not found. Scanning directory for file paths...", flush=True)
        all_files = []
        file_counter = 0
        for root, _, files in os.walk(folder, topdown=True):
            for file in files:
                file_counter += 1
                all_files.append(os.path.join(root, file))
                if file_counter % 1000 == 0:
                    print(f"Scanned {file_counter} files so far...", flush=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            for file_path in all_files:
                f.write(file_path + "\n")
        print(f"Cached {len(all_files)} file paths to {cache_file}", flush=True)
        return all_files

def PerformForFilesInFolders(Folder: str, DestinationFolder: str):
    results = []  # For storing classification results for Excel
    processed_log = load_processed_files()
    skipped_files = load_skipped_files()

    total_all_files = get_all_file_paths(Folder, "all_files.txt")
    total_files_count = len(total_all_files)

    new_files = [file_path for file_path in total_all_files if file_path not in processed_log]
    total_new_files = len(new_files)
    print(f"Total files in folder: {total_files_count}", flush=True)
    print(f"New files detected: {total_new_files}", flush=True)
    if total_new_files == 0:
        print("No new files found in the folder.", flush=True)
        return

    files_to_process = new_files[:BATCH_SIZE]

    ocr_counter = 0
    ocr_yes = 0
    ocr_no = 0
    batch_count = 0

    # REMOVED TIMEOUT - Process files until completion
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            future_to_file = {executor.submit(process_file, file_path): file_path for file_path in files_to_process}

            # Wait for ALL futures to complete (no timeout)
            for future in concurrent.futures.as_completed(future_to_file):
                file_path = future_to_file[future]
                try:
                    file_name, result, ocr_flag, error_msg = future.result()
                    results.append([file_name, result, ocr_flag, error_msg])
                    processed_log.add(file_path)
                    batch_count += 1

                    if batch_count % 50 == 0:
                        print(f"Processed {batch_count} files, sleeping for 5 seconds to avoid API rate limits...", flush=True)
                        time.sleep(5)

                    if ocr_flag == "OCR":
                        ocr_counter += 1
                        if result == "YES":
                            ocr_yes += 1
                        elif result == "NO":
                            ocr_no += 1

                    print(f"Batch Progress: {batch_count}/{len(files_to_process)} files processed.", flush=True)

                except Exception as exc:
                    print(f"❌ Error processing file: {file_path}. Exception: {exc}", flush=True)
                    skipped_files.add(file_path)
                    processed_log.add(file_path)

    except Exception as e:
        print(f"🔥 An error occurred during batch processing: {e}", flush=True)

    finally:
        print(f"🧾 Finalizing processed files log with {len(processed_log)} entries...", flush=True)
        save_processed_files(processed_log)
        save_skipped_files(skipped_files)
        print("✅ Processed files and skipped files logs updated.", flush=True)

    print(f"\n✅ Batch complete: Processed {batch_count} files in this run.", flush=True)
    print(f"📦 Total files in folder (to be eventually processed): {total_files_count}", flush=True)
    print(f"\n🔍 Total times OCR was used: {ocr_counter}", flush=True)
    print(f"✅ OCR results - YES: {ocr_yes}, NO: {ocr_no}", flush=True)

    print("\n📤 Summary of files processed in this batch:", flush=True)
    save_results_to_excel(results)

def main():
    print("Starting batch processing...", flush=True)
    PerformForFilesInFolders(SOURCE_FOLDER, DESTINATION_FOLDER)
    print("Batch processing completed.", flush=True)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted by user. Finalizing logs and exiting...", flush=True)
        save_processed_files(load_processed_files())
        save_skipped_files(load_skipped_files())
        sys.exit(0)