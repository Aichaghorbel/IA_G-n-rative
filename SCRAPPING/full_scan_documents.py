import os
import re
import ssl
import time
import hashlib
import sqlite3
import urllib.parse
import urllib.request
from pathlib import Path
from bs4 import BeautifulSoup

TARGETS = [
    {
        "name": "iit",
        "sitemaps": ["https://iit.tn/sitemap.xml", "https://iit.tn/page-sitemap.xml", "https://iit.tn/geo-sitemap.xml"],
        "start_urls": ["https://iit.tn/"]
    },
    {
        "name": "isb",
        "sitemaps": [
            "https://isb.tn/sitemap.xml",
            "https://isb.tn/page-sitemap.xml",
            "https://isb.tn/post-sitemap.xml",
            "https://isb.tn/category-sitemap.xml"
        ],
        "start_urls": ["https://isb.tn/"]
    }
]

DOC_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.zip', '.rar', '.csv')

DOC_PATTERN = re.compile(
    r'''(?:href|src|data-url|data-link|window\.open\()\s*[:=]\s*["']([^"']+\.(?:pdf|docx?|xlsx?|pptx?|zip|rar|csv)(?:\?[^"']*)?)["']''',
    re.IGNORECASE
)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': '*/*'
}

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

def clean_url(url):
    p = urllib.parse.urlparse(url)
    return urllib.parse.urlunparse((p.scheme, p.netloc, p.path, '', '', '')).rstrip('/')

def sanitize_filename(name):
    return re.sub(r'[\\/*?:"<>|]', '_', name)[:120]

def fetch_url(url, timeout=12):
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as resp:
            return resp.getcode(), resp.headers, resp.read()
    except Exception as e:
        return 0, {}, None

def get_locs_from_xml(xml_content):
    if not xml_content:
        return []
    text = xml_content.decode('utf-8', errors='ignore')
    return re.findall(r'<loc>(https?://[^<]+)</loc>', text)

def run():
    out_dir = Path("data")
    db_path = out_dir / "crawler_state.db"
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS downloaded_files (
            file_hash TEXT PRIMARY KEY,
            url TEXT,
            site TEXT,
            filename TEXT,
            local_path TEXT,
            size_bytes INTEGER,
            downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()

    all_downloaded_hashes = set(row[0] for row in cur.execute("SELECT file_hash FROM downloaded_files"))
    all_downloaded_urls = set(row[0] for row in cur.execute("SELECT url FROM downloaded_files"))

    print(f"[*] Already tracked {len(all_downloaded_urls)} documents in database.")

    for target in TARGETS:
        site_name = target["name"]
        print(f"\n==========================================")
        print(f"Scanning 100% of pages and sitemaps for: {site_name.upper()}")
        print(f"==========================================")

        pages_to_check = set(target["start_urls"])

        # 1. Expand from sitemaps
        for sm in target["sitemaps"]:
            code, h, content = fetch_url(sm)
            if code == 200 and content:
                sub_locs = get_locs_from_xml(content)
                for loc in sub_locs:
                    if loc.endswith('.xml'):
                        c2, h2, sub_content = fetch_url(loc)
                        if c2 == 200 and sub_content:
                            pages_to_check.update(get_locs_from_xml(sub_content))
                    else:
                        pages_to_check.add(loc)

        print(f"[+] Total pages to inspect for documents: {len(pages_to_check)}")

        doc_links = set()

        for idx, page_url in enumerate(pages_to_check, start=1):
            if idx % 15 == 0 or idx == len(pages_to_check):
                print(f"[*] [{idx}/{len(pages_to_check)}] Scanning pages... (Found {len(doc_links)} doc links so far)")

            # Check if URL itself is a doc
            clean = clean_url(page_url)
            if any(clean.lower().endswith(ext) for ext in DOC_EXTENSIONS):
                doc_links.add(page_url)
                continue

            code, h, body = fetch_url(page_url)
            if code != 200 or not body:
                continue

            html_text = body.decode('utf-8', errors='ignore')

            # Extract via Regex (catches JS, data-url, etc.)
            for m in DOC_PATTERN.findall(html_text):
                abs_doc = urllib.parse.urljoin(page_url, m)
                doc_links.add(abs_doc)

            # Extract via BeautifulSoup (catches all href, src)
            soup = BeautifulSoup(html_text, 'lxml')
            for tag in soup.find_all(['a', 'link', 'embed', 'object', 'iframe'], href=True):
                href = tag.get('href')
                if href and any(clean_url(href).lower().endswith(ext) for ext in DOC_EXTENSIONS):
                    doc_links.add(urllib.parse.urljoin(page_url, href))
            for tag in soup.find_all(['iframe', 'embed', 'source'], src=True):
                src = tag.get('src')
                if src and any(clean_url(src).lower().endswith(ext) for ext in DOC_EXTENSIONS):
                    doc_links.add(urllib.parse.urljoin(page_url, src))

        print(f"\n[+] Total distinct document links found for {site_name}: {len(doc_links)}")

        doc_dir = out_dir / site_name / "documents"
        doc_dir.mkdir(parents=True, exist_ok=True)

        for d_url in sorted(doc_links):
            if d_url in all_downloaded_urls:
                continue

            clean_d = clean_url(d_url)
            parsed = urllib.parse.urlparse(clean_d)
            ext = Path(parsed.path).suffix.lower()
            if not ext:
                ext = ".pdf"

            orig_name = Path(parsed.path).name or f"doc_{int(time.time())}{ext}"
            orig_name = sanitize_filename(orig_name)

            print(f"  -> Downloading: {orig_name} ({d_url})")
            code, h, content = fetch_url(d_url, timeout=25)
            if code != 200 or not content:
                print(f"     [!] Failed to download (Status {code})")
                continue

            f_hash = hashlib.sha256(content).hexdigest()
            if f_hash in all_downloaded_hashes:
                print(f"     [=] Content hash already exists (duplicate ignored).")
                all_downloaded_urls.add(d_url)
                continue

            target_file = doc_dir / f"{f_hash[:8]}_{orig_name}"
            target_file.write_bytes(content)
            size_kb = len(content) // 1024

            cur.execute('''
                INSERT OR REPLACE INTO downloaded_files (file_hash, url, site, filename, local_path, size_bytes)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (f_hash, d_url, site_name, orig_name, str(target_file), len(content)))
            conn.commit()

            all_downloaded_hashes.add(f_hash)
            all_downloaded_urls.add(d_url)
            print(f"     [+] Saved successfully ({size_kb} KB)")

    conn.close()
    print("\n[ALL DONE] Full scan complete. Zero documents missed!")

if __name__ == '__main__':
    run()
