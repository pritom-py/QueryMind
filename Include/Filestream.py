# Filestream.py
from spire.doc import *
from spire.doc.common import *
from pypdf import PdfReader
from typing import Tuple
import shutil
import os
import json
import threading
import tempfile
from striprtf.striprtf import rtf_to_text
import re

# OCR
from pdf2image import convert_from_path
import pytesseract
import cv2
import numpy as np

def Extract_Text_From_DOCX(FileName: str) -> Tuple[str, str]:
    """Extract clean, full text from DOCX with header/footer removal."""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as temp_file:
            shutil.copy2(FileName, temp_file.name)
            temp_path = temp_file.name

        doc = Document()
        doc.LoadFromFile(temp_path)
        raw_text = doc.GetText()
        doc.Close()
        os.remove(temp_path)

        # CLEAN TEXT
        lines = [line.strip() for line in raw_text.split('\n')]
        clean_lines = []
        for line in lines:
            if not line:
                continue
            if re.match(r'^\d+$', line):  # page number
                continue
            if len(line) < 3:
                continue
            if any(kw in line.lower() for kw in ['header', 'footer', 'page', 'confidential']):
                continue
            clean_lines.append(line)
        
        clean_text = '\n'.join(clean_lines)
        return clean_text, ""

    except Exception as ex:
        if "long" in str(ex).lower() or "List level" in str(ex):
            return "__LONG_FILE_NAME_ERROR__", str(ex)
        return "", str(ex)


def Extract_Text_From_RTF(file_path: str) -> Tuple[str, str]:
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".rtf", mode="w", encoding="utf-8") as temp_file:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                temp_file.write(f.read())
            temp_path = temp_file.name

        with open(temp_path, "r", encoding="utf-8") as f:
            rtf_data = f.read()
        os.remove(temp_path)
        return rtf_to_text(rtf_data), ""
    except Exception as ex:
        if "long" in str(ex).lower():
            return "__LONG_FILE_NAME_ERROR__", str(ex)
        return "", str(ex)


def Extract_Text_From_pdf(FileName: str) -> Tuple[str, str]:
    pdf_text = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
            shutil.copy2(FileName, temp_file.name)
            temp_path = temp_file.name

        pdf = PdfReader(temp_path)
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            pdf_text += f"--- Page {i+1} ---\n{text}\n"
        os.remove(temp_path)
        return pdf_text, ""
    except Exception as ex:
        return "", str(ex)


def Extract_Text_From_PDF_OCR(file_path: str, dpi: int = 300) -> Tuple[str, str]:
    """OCR first 3 pages with Bangla+English support."""
    text = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
            shutil.copy2(file_path, temp_file.name)
            temp_path = temp_file.name

        pages = convert_from_path(temp_path, dpi=dpi, first_page=1, last_page=3)
        for i, page in enumerate(pages):
            img = cv2.cvtColor(np.array(page), cv2.COLOR_RGB2BGR)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            page_text = pytesseract.image_to_string(gray, lang='eng+ben')
            text += f"--- OCR Page {i+1} ---\n{page_text}\n"
        os.remove(temp_path)
        return text, ""
    except Exception as ex:
        return "", str(ex)


def CopyFile(FileName: str, SourceAddress: str, DestinationAddress: str) -> None:
    def _copy():
        try:
            os.makedirs(DestinationAddress, exist_ok=True)
            src = os.path.join(SourceAddress, FileName)
            dest = os.path.join(DestinationAddress, FileName)
            base, ext = os.path.splitext(FileName)
            counter = 1
            while os.path.exists(dest):
                dest = os.path.join(DestinationAddress, f"{base} ({counter}){ext}")
                counter += 1
            shutil.copy2(src, dest)
        except Exception as e:
            print(f"Copy failed: {e}")
    threading.Thread(target=_copy, daemon=True).start()


def update_ocr_log(file_path: str, log_file: str = "ocr.json") -> None:
    try:
        ocr_list = []
        if os.path.exists(log_file):
            with open(log_file, "r", encoding="utf-8") as f:
                try: ocr_list = json.load(f)
                except: ocr_list = []
        if file_path not in ocr_list:
            ocr_list.append(file_path)
        with open(log_file, "w", encoding="utf-8") as f:
            json.dump(ocr_list, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"OCR log error: {e}")