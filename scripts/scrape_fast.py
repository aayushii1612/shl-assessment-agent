"""
Fast scraper for SHL catalog - list pages only (no detail pages).
Gets name, test_type, and constructs URLs.
"""
import requests
from bs4 import BeautifulSoup
import json
import time
import re
import sys
import os

BASE_URL = "https://www.shl.com/solutions/products/product-catalog/"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

TEST_TYPE_MAP = {
    "A": "Ability & Aptitude",
    "B": "Biodata & Situational Judgment",
    "C": "Competencies",
    "D": "Development & 360",
    "E": "Assessment Exercises",
    "K": "Knowledge & Skills",
    "P": "Personality & Behavior",
    "S": "Simulations",
}

def fetch_list_page(start: int) -> list:
    params = {"start": start, "type": 1}
    resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    assessments = []
    
    # Find table rows
    tables = soup.find_all("table")
    for table in tables:
        # Check if this is the Individual Test Solutions table
        header = table.find("th") or table.find("thead")
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) >= 4:
                name_cell = cells[0]
                link = name_cell.find("a")
                
                if link:
                    name = link.get_text(strip=True)
                    href = link.get("href", "")
                    if href.startswith("/"):
                        url = "https://www.shl.com" + href
                    elif href.startswith("http"):
                        url = href
                    else:
                        url = ""
                else:
                    name = name_cell.get_text(strip=True)
                    url = ""
                
                if not name or name.lower() in ("individual test solutions", "pre-packaged job solutions"):
                    continue
                
                # Remote testing check mark
                remote = "Yes" if cells[1].find("span") or cells[1].get_text(strip=True) else "No"
                adaptive = "Yes" if cells[2].find("span") or cells[2].get_text(strip=True) else "No"
                
                # Test type codes
                test_type_raw = cells[3].get_text(strip=True) if len(cells) > 3 else ""
                test_types = [t.strip() for t in re.findall(r'[A-Z]', test_type_raw) if t in TEST_TYPE_MAP]
                
                assessments.append({
                    "name": name,
                    "url": url,
                    "test_type": " ".join(test_types),
                    "remote_testing": remote,
                    "adaptive_irt": adaptive,
                })
    
    return assessments


def main():
    all_assessments = []
    print("Scraping SHL catalog (Individual Test Solutions)...", flush=True)
    
    for page_num in range(32):
        start = page_num * 12
        print(f"  Page {page_num+1}/32 (start={start})...", flush=True)
        try:
            items = fetch_list_page(start)
            if not items:
                print(f"    Empty page, stopping.", flush=True)
                break
            all_assessments.extend(items)
        except Exception as e:
            print(f"    Error: {e}", flush=True)
        time.sleep(0.3)
    
    # Deduplicate
    seen = set()
    unique = []
    for a in all_assessments:
        if a["name"] not in seen:
            seen.add(a["name"])
            unique.append(a)
    
    print(f"\nTotal: {len(unique)} unique assessments", flush=True)
    
    output_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "catalog.json")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(unique, f, indent=2)
    print(f"Saved to {output_path}", flush=True)


if __name__ == "__main__":
    main()
