"""Enrich catalog items with descriptions from detail pages."""
import requests
import json
import time
import sys
import os
from bs4 import BeautifulSoup

HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'}
CATALOG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "catalog.json")


def get_description(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return ''
        soup = BeautifulSoup(r.text, 'html.parser')
        # Find product description - usually in product-catalog__info div
        desc = soup.find('div', class_='product-catalog__info')
        if desc:
            return desc.get_text(strip=True)[:500]
        # Try meta description
        meta = soup.find('meta', attrs={'name': 'description'})
        if meta:
            return meta.get('content', '')[:500]
        # Try first substantial paragraph
        for p in soup.find_all('p'):
            text = p.get_text(strip=True)
            if len(text) > 50:
                return text[:500]
        return ''
    except Exception as e:
        return ''


def main():
    with open(CATALOG_PATH, 'r') as f:
        catalog = json.load(f)
    
    print(f"Enriching {len(catalog)} items with descriptions...", flush=True)
    enriched = 0
    
    for i, item in enumerate(catalog):
        if i % 25 == 0:
            print(f"  Progress: {i}/{len(catalog)} ({enriched} enriched)", flush=True)
        
        if item.get('description'):
            enriched += 1
            continue
        
        desc = get_description(item['url'])
        if desc:
            item['description'] = desc
            enriched += 1
        
        time.sleep(0.3)
    
    print(f"\nDone. Enriched {enriched}/{len(catalog)} items.", flush=True)
    
    with open(CATALOG_PATH, 'w') as f:
        json.dump(catalog, f, indent=2)
    print(f"Saved to {CATALOG_PATH}", flush=True)


if __name__ == "__main__":
    main()
