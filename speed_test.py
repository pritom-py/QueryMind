import os
import json
import timeit

JSON_FILENAME = "processed_files.json"
TXT_FILENAME = "processed_files.txt"

# Check if the JSON file exists.
if not os.path.exists(JSON_FILENAME):
    print(f"{JSON_FILENAME} does not exist.")
    exit(1)

# Load JSON file and create a text file copy (one file per line).
with open(JSON_FILENAME, "r", encoding="utf-8") as f:
    processed_files = json.load(f)

with open(TXT_FILENAME, "w", encoding="utf-8") as f:
    for file_path in processed_files:
        f.write(file_path + "\n")

print(f"Created text copy: {TXT_FILENAME}")

# Define functions for timing.
def load_json_file():
    with open(JSON_FILENAME, "r", encoding="utf-8") as f:
        return json.load(f)

def load_txt_file():
    with open(TXT_FILENAME, "r", encoding="utf-8") as f:
        return f.read().splitlines()

# Number of iterations for benchmarking.
iterations = 1000

json_time = timeit.timeit(load_json_file, number=iterations)
txt_time = timeit.timeit(load_txt_file, number=iterations)

avg_json_time = json_time / iterations
avg_txt_time = txt_time / iterations

print(f"Average JSON parsing time: {avg_json_time:.8f} seconds per run")
print(f"Average text file reading time: {avg_txt_time:.8f} seconds per run")

# Calculate and report how much faster text parsing is.
if avg_json_time > 0:
    speedup = ((avg_json_time - avg_txt_time) / avg_json_time) * 100
    print(f"TXT parsing is {speedup:.2f}% faster than JSON parsing.")
else:
    print("JSON parsing time is 0, cannot compute speedup.")
