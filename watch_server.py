import time
import os
import queue
import threading
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# IMPORT your existing system (QueryMind CV classifier)
from main import process_file   # <-- keep main.py as-is

# -------------------------
# CONFIGURATION
# -------------------------

WATCH_FOLDER = r"\\server\MSL-DATA"  # Root folder to watch
DESTINATION_FOLDER = r"\\server\MSL-DATA\QueryMind CVs\BIDDING"

ALLOWED_EXTENSIONS = (".pdf", ".doc", ".docx", ".rtf")

# Exclude destination folder to prevent infinite processing loop
EXCLUDED_FOLDERS = [
    DESTINATION_FOLDER
]

# -------------------------
# THREAD-SAFE QUEUE
# -------------------------
file_queue = queue.Queue()
queued_files = set()
queue_lock = threading.Lock()

# -------------------------
# HELPER FUNCTIONS
# -------------------------

def wait_until_file_ready(file_path, timeout=120):
    """Wait until the file is fully copied and accessible."""
    start = time.time()
    while True:
        try:
            with open(file_path, "rb"):
                return True
        except Exception:
            if time.time() - start > timeout:
                return False
            time.sleep(1)

def is_in_excluded_folder(file_path: str) -> bool:
    """Check if a file is inside any folder to be excluded from watching."""
    file_path = os.path.abspath(file_path)
    for excluded in EXCLUDED_FOLDERS:
        if file_path.startswith(os.path.abspath(excluded)):
            return True
    return False

# -------------------------
# WATCHDOG HANDLER
# -------------------------

class CVWatchHandler(FileSystemEventHandler):
    def on_created(self, event):
        self.handle(event.src_path, event.is_directory)

    def on_moved(self, event):
        self.handle(event.dest_path, event.is_directory)

    def handle(self, file_path, is_dir):
        if is_dir:
            return

        # Ignore destination folder to prevent loop
        if is_in_excluded_folder(file_path):
            return

        file_lower = file_path.lower()
        if not file_lower.endswith(ALLOWED_EXTENSIONS):
            return

        with queue_lock:
            if file_path in queued_files:
                return
            queued_files.add(file_path)

        print(f"🆕 Detected new file: {file_path}", flush=True)
        file_queue.put(file_path)

# -------------------------
# WORKER THREAD
# -------------------------

def worker():
    while True:
        file_path = file_queue.get()

        if not wait_until_file_ready(file_path):
            print(f"⏳ File not ready, skipped: {file_path}", flush=True)
            file_queue.task_done()
            continue

        try:
            file_name, result, ocr_flag, error_msg = process_file(file_path)

            print(
                f"📄 {file_name} | "
                f"Result: {result} | "
                f"OCR: {ocr_flag} | "
                f"Error: {error_msg}",
                flush=True
            )

        except Exception as e:
            print(f"❌ Failed processing {file_path}: {e}", flush=True)

        finally:
            with queue_lock:
                queued_files.discard(file_path)
            file_queue.task_done()

# -------------------------
# START WORKERS
# -------------------------

def start_workers(count=3):
    for _ in range(count):
        t = threading.Thread(target=worker, daemon=True)
        t.start()

# -------------------------
# START WATCHER
# -------------------------

def start_watching():
    start_workers(count=3)

    observer = Observer()
    handler = CVWatchHandler()
    observer.schedule(handler, WATCH_FOLDER, recursive=True)

    observer.start()
    print(f"👀 Watching folder: {WATCH_FOLDER}", flush=True)

    try:
        while True:
            time.sleep(5)
    except KeyboardInterrupt:
        observer.stop()
        print("🛑 Watch server stopped", flush=True)

    observer.join()

# -------------------------
# MAIN
# -------------------------

if __name__ == "__main__":
    start_watching()
