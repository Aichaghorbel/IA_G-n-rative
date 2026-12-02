import os
import re
import time
import hashlib
import sqlite3
import urllib.parse
from pathlib import Path
from collections import deque
import requests
from bs4 import BeautifulSoup

# Targets configuration
SITES_CONFIG = [
    {
        "name": "iit",
        "start_url": "https://iit.tn/",
        "allowed_domains": ["iit.tn", "www.iit.tn"],
    },
    {
        "name": "isb",
        "start_url": "https://isb.tn/",
        "allowed_domains": ["isb.tn", "www.isb.tn"],
    }
]

# File extensions to download
DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".csv", ".rtf", ".odt", ".ods", ".odp", ".zip", ".rar"
}

# Webpage / ignore extensions
IMAGE_OR_MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".avi", ".mov", ".wmv", ".css", ".js", ".woff", ".woff2", ".ttf"
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr,fr-FR;q=0.9,en;q=0.8,ar;q=0.7",
}

class SmartScraper:
    def __init__(self, output_dir="data", db_path="data/crawler_state.db", request_delay=0.5):
        self.output_dir = Path(output_dir)
        self.request_delay = request_delay
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.session.verify = False  # Ignore self-signed/invalid SSL certificates if any
        
        # Suppress insecure request warnings
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        # Setup directories
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS visited_urls (
                url TEXT PRIMARY KEY,
                site TEXT,
                status_code INTEGER,
                content_type TEXT,
                is_document INTEGER,
                local_path TEXT,
                visited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS downloaded_files (
                file_hash TEXT PRIMARY KEY,
                url TEXT,
                site TEXT,
                filename TEXT,
                local_path TEXT,
                size_bytes INTEGER,
                downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        conn.close()

    def is_url_visited(self, url):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM visited_urls WHERE url = ?", (url,))
        res = cur.fetchone()
        conn.close()
        return res is not None

    def record_visited_url(self, url, site, status_code, content_type, is_document, local_path):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            INSERT OR REPLACE INTO visited_urls (url, site, status_code, content_type, is_document, local_path)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (url, site, status_code, content_type, 1 if is_document else 0, str(local_path) if local_path else ""))
        conn.commit()
        conn.close()

    def is_file_downloaded(self, file_hash):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT local_path FROM downloaded_files WHERE file_hash = ?", (file_hash,))
        res = cur.fetchone()
        conn.close()
        return res[0] if res else None

    def record_downloaded_file(self, file_hash, url, site, filename, local_path, size_bytes):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            INSERT OR REPLACE INTO downloaded_files (file_hash, url, site, filename, local_path, size_bytes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (file_hash, url, site, filename, str(local_path), size_bytes))
        conn.commit()
        conn.close()

    def clean_url(self, url):
        parsed = urllib.parse.urlparse(url)
        # Remove fragment (#)
        clean = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, ""))
        return clean.rstrip("/")

    def sanitize_filename(self, name):
        name = re.sub(r'[\\/*?:"<>|]', "_", name)
        return name[:150]

    def download_document(self, url, site, doc_ext):
        site_doc_dir = self.output_dir / site / "documents"
        site_doc_dir.mkdir(parents=True, exist_ok=True)

        parsed = urllib.parse.urlparse(url)
        orig_name = Path(parsed.path).name or f"document_{int(time.time())}{doc_ext}"
        if not orig_name.lower().endswith(doc_ext):
            orig_name += doc_ext
        orig_name = self.sanitize_filename(orig_name)

        try:
            with self.session.get(url, stream=True, timeout=20) as r:
                if r.status_code != 200:
                    print(f"[-] Failed downloading doc ({r.status_code}): {url}")
                    self.record_visited_url(url, site, r.status_code, "", True, "")
                    return

                # Read content and compute hash to prevent storing duplicate files
                content = r.content
                file_hash = hashlib.sha256(content).hexdigest()
                
                existing_path = self.is_file_downloaded(file_hash)
                if existing_path:
                    print(f"[=] Duplicate document already saved: {orig_name}")
                    self.record_visited_url(url, site, r.status_code, r.headers.get("Content-Type", ""), True, existing_path)
                    return

                target_file = site_doc_dir / f"{file_hash[:8]}_{orig_name}"
                target_file.write_bytes(content)
                size_bytes = len(content)

                self.record_downloaded_file(file_hash, url, site, orig_name, target_file, size_bytes)
                self.record_visited_url(url, site, r.status_code, r.headers.get("Content-Type", ""), True, target_file)
                print(f"[+] Downloaded ({size_bytes // 1024} KB): {orig_name}")

        except Exception as e:
            print(f"[!] Error downloading {url}: {e}")
            self.record_visited_url(url, site, 0, "", True, "")

    def crawl_site(self, site_cfg):
        site_name = site_cfg["name"]
        start_url = site_cfg["start_url"]
        allowed_domains = site_cfg["allowed_domains"]

        site_pages_dir = self.output_dir / site_name / "pages"
        site_pages_dir.mkdir(parents=True, exist_ok=True)

        queue = deque([start_url])
        visited_in_memory = set()

        print(f"\n==========================================")
        print(f"Starting crawl for {site_name.upper()} ({start_url})")
        print(f"==========================================")

        while queue:
            current_url = queue.popleft()
            current_url = self.clean_url(current_url)

            if current_url in visited_in_memory or self.is_url_visited(current_url):
                continue

            visited_in_memory.add(current_url)

            # Check if this URL is directly pointing to a known document format
            parsed = urllib.parse.urlparse(current_url)
            ext = Path(parsed.path).suffix.lower()

            if ext in DOCUMENT_EXTENSIONS:
                self.download_document(current_url, site_name, ext)
                time.sleep(self.request_delay)
                continue

            if ext in IMAGE_OR_MEDIA_EXTENSIONS:
                continue

            print(f"[*] Crawling page: {current_url}")
            try:
                resp = self.session.get(current_url, timeout=15)
                status = resp.status_code
                content_type = resp.headers.get("Content-Type", "").lower()

                # Check if response is actually a document sent via header
                is_doc_mime = any(t in content_type for t in ["pdf", "msword", "wordprocessingml", "spreadsheet", "presentation", "octet-stream"])
                
                if is_doc_mime and not ("text/html" in content_type):
                    self.download_document(current_url, site_name, ext or ".bin")
                    time.sleep(self.request_delay)
                    continue

                if status != 200 or "text/html" not in content_type:
                    self.record_visited_url(current_url, site_name, status, content_type, False, "")
                    continue

                # Save raw HTML page
                url_slug = self.sanitize_filename(parsed.path.strip("/").replace("/", "_") or "index")
                page_filename = f"{url_slug}_{hashlib.md5(current_url.encode()).hexdigest()[:6]}.html"
                page_path = site_pages_dir / page_filename
                page_path.write_text(resp.text, encoding="utf-8", errors="replace")

                self.record_visited_url(current_url, site_name, status, content_type, False, page_path)

                # Parse links
                soup = BeautifulSoup(resp.text, "lxml")
                for tag in soup.find_all(["a", "link", "iframe"], href=True):
                    href = tag.get("href") or tag.get("src")
                    if not href:
                        continue

                    # Ignore mailto, tel, javascript, etc.
                    if any(href.lower().startswith(p) for p in ["mailto:", "tel:", "javascript:", "#"]):
                        continue

                    abs_url = urllib.parse.urljoin(current_url, href)
                    clean_abs = self.clean_url(abs_url)
                    p_abs = urllib.parse.urlparse(clean_abs)

                    # Keep only URLs within allowed domains or document links
                    ext_check = Path(p_abs.path).suffix.lower()
                    if p_abs.netloc in allowed_domains:
                        if clean_abs not in visited_in_memory and not self.is_url_visited(clean_abs):
                            queue.append(clean_abs)
                    elif ext_check in DOCUMENT_EXTENSIONS:
                        # Allow document links hosted on subdomains or CDNs
                        if any(dom in p_abs.netloc for dom in allowed_domains):
                            if clean_abs not in visited_in_memory and not self.is_url_visited(clean_abs):
                                queue.append(clean_abs)

                time.sleep(self.request_delay)

            except Exception as ex:
                print(f"[!] Error fetching {current_url}: {ex}")
                self.record_visited_url(current_url, site_name, 0, "", False, "")

        print(f"[OK] Crawling finished for {site_name}")

def main():
    scraper = SmartScraper(output_dir="data", request_delay=0.4)
    for site in SITES_CONFIG:
        scraper.crawl_site(site)

if __name__ == "__main__":
    main()
