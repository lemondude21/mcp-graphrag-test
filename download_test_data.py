import os
import requests

# Pointing exactly to the datasets/Aventro Motors/pdf folder
REPO_API_URL = "https://api.github.com/repos/udayallu/RAG-Multi-Corpus/contents/datasets/Aventro%20Motors/pdf"
TARGET_DIR = "./data"

os.makedirs(TARGET_DIR, exist_ok=True)

print("Fetching file list from target PDF directory...")
response = requests.get(REPO_API_URL)
if response.status_code != 200:
    print(f"Failed to access repository. Status code: {response.status_code}")
    exit()

files = response.json()
pdf_count = 0

for file_item in files:
    if file_item["type"] == "file":
        file_name = file_item["name"]
        download_url = file_item["download_url"]
        
        print(f"Downloading: {file_name}...")
        file_data = requests.get(download_url).content
        
        with open(os.path.join(TARGET_DIR, file_name), "wb") as f:
            f.write(file_data)
        pdf_count += 1

print(f"\nSuccess! Placed {pdf_count} test PDFs directly into '{TARGET_DIR}'.")