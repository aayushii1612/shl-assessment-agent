"""
Scrape the SHL Product Catalog (Individual Test Solutions only).
Fetches all pages, extracts assessment names, test types, and detail page URLs.
Then fetches each detail page for richer metadata (description, duration, languages).
"""

import requests
from bs4 import BeautifulSoup
import json
import time
import re
import os

BASE_URL = "https://www.shl.com/solutions/products/product-catalog/"
DETAIL_BASE = "https://www.shl.com/products/product-catalog/view/"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "catalog.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

# Test type code to description mapping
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


def slugify_name(name: str) -> str:
    """Convert assessment name to URL slug."""
    slug = name.lower()
    # Remove special characters but keep spaces for now
    slug = re.sub(r'[().]', '', slug)
    slug = re.sub(r'[&]', 'and', slug)
    slug = re.sub(r'[+]', '', slug)
    slug = re.sub(r'[/]', '-', slug)
    slug = re.sub(r'[^a-z0-9\s-]', '', slug)
    slug = re.sub(r'\s+', '-', slug.strip())
    slug = re.sub(r'-+', '-', slug)
    slug = slug.strip('-')
    return slug


def fetch_list_page(start: int) -> list:
    """Fetch a single list page and extract assessment rows."""
    params = {"start": start, "type": 1}  # type=1 is Individual Test Solutions
    
    try:
        resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"  Error fetching page start={start}: {e}")
        return []
    
    soup = BeautifulSoup(resp.text, "html.parser")
    assessments = []
    
    # Find all tables on the page
    tables = soup.find_all("table")
    
    for table in tables:
        # Look for rows with assessment data
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) >= 4:
                # First cell: name (may contain a link)
                name_cell = cells[0]
                link = name_cell.find("a")
                
                name = ""
                url = ""
                
                if link:
                    name = link.get_text(strip=True)
                    href = link.get("href", "")
                    if href:
                        if href.startswith("http"):
                            url = href
                        elif href.startswith("/"):
                            url = "https://www.shl.com" + href
                else:
                    name = name_cell.get_text(strip=True)
                
                if not name:
                    continue
                
                # Check remote testing (cell 1) and adaptive (cell 2)
                remote_testing = bool(cells[1].get_text(strip=True)) if len(cells) > 1 else False
                adaptive_irt = bool(cells[2].get_text(strip=True)) if len(cells) > 2 else False
                
                # Test type (last cell)
                test_type_text = cells[3].get_text(strip=True) if len(cells) > 3 else ""
                test_types = [t.strip() for t in test_type_text.split() if t.strip() in TEST_TYPE_MAP]
                
                if not url:
                    slug = slugify_name(name)
                    url = f"{DETAIL_BASE}{slug}/"
                
                assessments.append({
                    "name": name,
                    "url": url,
                    "test_type": " ".join(test_types),
                    "test_type_descriptions": [TEST_TYPE_MAP.get(t, t) for t in test_types],
                    "remote_testing": remote_testing,
                    "adaptive_irt": adaptive_irt,
                })
    
    return assessments


def fetch_detail_page(url: str) -> dict:
    """Fetch detail page for an assessment to get description, duration, languages."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return {}
    except requests.RequestException:
        return {}
    
    soup = BeautifulSoup(resp.text, "html.parser")
    details = {}
    
    # Try to extract description
    desc_elem = soup.find("div", class_="product-catalog-description")
    if not desc_elem:
        desc_elem = soup.find("div", class_="product-description")
    if not desc_elem:
        # Try meta description
        meta = soup.find("meta", attrs={"name": "description"})
        if meta:
            details["description"] = meta.get("content", "")
    else:
        details["description"] = desc_elem.get_text(strip=True)
    
    # Try to extract structured data from the detail page
    # Look for duration, languages, etc. in various page structures
    page_text = soup.get_text()
    
    # Duration
    duration_match = re.search(r'(\d+)\s*minutes?', page_text, re.IGNORECASE)
    if duration_match:
        details["duration_minutes"] = int(duration_match.group(1))
    
    # Languages - look for language lists
    lang_section = soup.find(string=re.compile(r'language', re.IGNORECASE))
    if lang_section:
        parent = lang_section.find_parent()
        if parent:
            next_elem = parent.find_next_sibling()
            if next_elem:
                details["languages"] = next_elem.get_text(strip=True)
    
    return details


def scrape_all():
    """Scrape the full Individual Test Solutions catalog."""
    all_assessments = []
    page = 0
    max_pages = 32  # Known from earlier investigation
    
    print("=== Scraping SHL Individual Test Solutions Catalog ===")
    print(f"Fetching {max_pages} pages...")
    
    for page_num in range(max_pages):
        start = page_num * 12
        print(f"  Page {page_num + 1}/{max_pages} (start={start})...")
        
        assessments = fetch_list_page(start)
        if not assessments:
            print(f"    No results on page {page_num + 1}, stopping.")
            break
        
        all_assessments.extend(assessments)
        time.sleep(0.5)  # Be polite
    
    print(f"\nScraped {len(all_assessments)} assessments from list pages.")
    
    # Fetch detail pages for richer metadata (sample or all)
    print("\nFetching detail pages for enrichment...")
    enriched_count = 0
    
    for i, assessment in enumerate(all_assessments):
        if i % 20 == 0:
            print(f"  Detail page {i+1}/{len(all_assessments)}...")
        
        details = fetch_detail_page(assessment["url"])
        if details:
            assessment.update(details)
            enriched_count += 1
        
        time.sleep(0.3)  # Be polite
    
    print(f"Enriched {enriched_count}/{len(all_assessments)} assessments with detail data.")
    
    # Deduplicate by name
    seen = set()
    unique = []
    for a in all_assessments:
        if a["name"] not in seen:
            seen.add(a["name"])
            unique.append(a)
    
    print(f"Final catalog: {len(unique)} unique assessments.")
    
    # Save
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(unique, f, indent=2)
    
    print(f"Saved to {OUTPUT_PATH}")
    return unique


if __name__ == "__main__":
    scrape_all()
