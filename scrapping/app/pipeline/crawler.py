"""Module de scraping web (crawl BFS + scan sitemaps) pour IIT & ISB."""

import hashlib
import re
import sqlite3
import time
import urllib.parse
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import urllib3
from bs4 import BeautifulSoup

from app.config import settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_SITES_CONFIG: List[Dict[str, Any]] = [
    {
        "name": "iit",
        "start_url": "https://iit.tn/",
        "allowed_domains": ["iit.tn", "www.iit.tn"],
        "sitemaps": [
            "https://iit.tn/sitemap.xml",
            "https://iit.tn/page-sitemap.xml",
            "https://iit.tn/geo-sitemap.xml",
        ],
    },
    {
        "name": "isb",
        "start_url": "https://isb.tn/",
        "allowed_domains": ["isb.tn", "www.isb.tn"],
        "sitemaps": [
            "https://isb.tn/sitemap.xml",
            "https://isb.tn/page-sitemap.xml",
            "https://isb.tn/post-sitemap.xml",
            "https://isb.tn/category-sitemap.xml",
        ],
    },
]

DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".csv", ".rtf", ".odt", ".ods", ".odp", ".zip", ".rar",
}

IMAGE_OR_MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".avi", ".mov", ".wmv", ".css", ".js", ".woff", ".woff2", ".ttf",
}

DOC_URL_PATTERN = re.compile(
    r"""(?:href|src|data-url|data-link|window\.open\()\s*[:=]\s*["']([^"']+\.(?:pdf|docx?|xlsx?|pptx?|zip|rar|csv)(?:\?[^"']*)?)["']""",
    re.IGNORECASE,
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr,fr-FR;q=0.9,en;q=0.8,ar;q=0.7",
}


class WebScraper:
    """Crawler incrémental avec suivi SQLite et déduplication SHA-256."""

    def __init__(
        self,
        output_dir: Optional[Path] = None,
        db_path: Optional[Path] = None,
        request_delay: Optional[float] = None,
    ):
        self.output_dir = Path(output_dir or settings.DATA_DIR)
        self.db_path = Path(db_path or (self.output_dir / "crawler_state.db"))
        self.request_delay = settings.REQUEST_DELAY_SECONDS if request_delay is None else request_delay
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self.session.verify = False
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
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

    @staticmethod
    def clean_url(url: str) -> str:
        parsed = urllib.parse.urlparse(url)
        clean = urllib.parse.urlunparse(
            (parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, "")
        )
        return clean.rstrip("/")

    @staticmethod
    def sanitize_filename(name: str) -> str:
        return re.sub(r'[\\/*?:"<>|]', "_", name)[:150]

    def _is_url_visited(self, url: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM visited_urls WHERE url = ?", (url,))
            return cur.fetchone() is not None

    def _record_visited_url(
        self, url: str, site: str, status_code: int, content_type: str, is_doc: bool, local_path: str
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO visited_urls (url, site, status_code, content_type, is_document, local_path)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (url, site, status_code, content_type, 1 if is_doc else 0, local_path),
            )
            conn.commit()

    def _get_downloaded_by_hash(self, file_hash: str) -> Optional[str]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT local_path FROM downloaded_files WHERE file_hash = ?", (file_hash,))
            row = cur.fetchone()
            return row[0] if row else None

    def _record_downloaded_file(
        self, file_hash: str, url: str, site: str, filename: str, local_path: Path, size_bytes: int
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO downloaded_files (file_hash, url, site, filename, local_path, size_bytes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (file_hash, url, site, filename, str(local_path), size_bytes),
            )
            conn.commit()

    def download_document(self, url: str, site: str, doc_ext: str) -> Optional[Dict[str, Any]]:
        site_doc_dir = self.output_dir / site / "documents"
        site_doc_dir.mkdir(parents=True, exist_ok=True)

        parsed = urllib.parse.urlparse(url)
        orig_name = Path(parsed.path).name or f"document_{int(time.time())}{doc_ext}"
        if doc_ext and not orig_name.lower().endswith(doc_ext):
            orig_name += doc_ext
        orig_name = self.sanitize_filename(orig_name)

        try:
            with self.session.get(url, stream=True, timeout=20) as resp:
                if resp.status_code != 200:
                    self._record_visited_url(url, site, resp.status_code, "", True, "")
                    return None

                content = resp.content
                file_hash = hashlib.sha256(content).hexdigest()
                existing_path = self._get_downloaded_by_hash(file_hash)
                if existing_path:
                    self._record_visited_url(
                        url, site, resp.status_code, resp.headers.get("Content-Type", ""), True, existing_path
                    )
                    return None

                target_file = site_doc_dir / f"{file_hash[:8]}_{orig_name}"
                target_file.write_bytes(content)
                self._record_downloaded_file(file_hash, url, site, orig_name, target_file, len(content))
                self._record_visited_url(
                    url, site, resp.status_code, resp.headers.get("Content-Type", ""), True, str(target_file)
                )
                return {
                    "document_id": f"{site}_{target_file.stem}",
                    "site": site,
                    "category": "documents",
                    "title": Path(orig_name).stem.replace("_", " ").replace("-", " "),
                    "source_url": url,
                    "file_path": str(target_file),
                    "content_hash": file_hash,
                }
        except Exception:
            self._record_visited_url(url, site, 0, "", True, "")
            return None

    def crawl_site(
        self,
        site_cfg: Dict[str, Any],
        *,
        max_pages: int = 200,
        force_rescan: bool = False,
    ) -> Dict[str, Any]:
        site_name = site_cfg["name"]
        start_url = site_cfg["start_url"]
        allowed_domains = site_cfg["allowed_domains"]

        site_pages_dir = self.output_dir / site_name / "pages"
        site_pages_dir.mkdir(parents=True, exist_ok=True)

        queue = deque([start_url])
        visited_mem = set()
        pages_saved = 0
        docs_downloaded = 0
        discovered_items: List[Dict[str, Any]] = []

        while queue and (pages_saved + docs_downloaded) < max_pages:
            current_url = self.clean_url(queue.popleft())
            if current_url in visited_mem:
                continue
            if not force_rescan and self._is_url_visited(current_url):
                continue

            visited_mem.add(current_url)
            parsed = urllib.parse.urlparse(current_url)
            ext = Path(parsed.path).suffix.lower()

            if ext in DOCUMENT_EXTENSIONS:
                doc_item = self.download_document(current_url, site_name, ext)
                if doc_item:
                    docs_downloaded += 1
                    discovered_items.append(doc_item)
                time.sleep(self.request_delay)
                continue

            if ext in IMAGE_OR_MEDIA_EXTENSIONS:
                continue

            try:
                resp = self.session.get(current_url, timeout=15)
                status = resp.status_code
                content_type = resp.headers.get("Content-Type", "").lower()

                is_doc_mime = any(
                    t in content_type
                    for t in ["pdf", "msword", "wordprocessingml", "spreadsheet", "presentation", "octet-stream"]
                )
                if is_doc_mime and "text/html" not in content_type:
                    doc_item = self.download_document(current_url, site_name, ext or ".bin")
                    if doc_item:
                        docs_downloaded += 1
                        discovered_items.append(doc_item)
                    time.sleep(self.request_delay)
                    continue

                if status != 200 or "text/html" not in content_type:
                    self._record_visited_url(current_url, site_name, status, content_type, False, "")
                    continue

                url_slug = self.sanitize_filename(parsed.path.strip("/").replace("/", "_") or "index")
                page_filename = f"{url_slug}_{hashlib.md5(current_url.encode()).hexdigest()[:6]}.html"
                page_path = site_pages_dir / page_filename
                page_bytes = resp.text.encode("utf-8", errors="replace")
                page_hash = hashlib.sha256(page_bytes).hexdigest()
                page_path.write_text(resp.text, encoding="utf-8", errors="replace")

                self._record_visited_url(current_url, site_name, status, content_type, False, str(page_path))
                pages_saved += 1
                discovered_items.append(
                    {
                        "document_id": f"{site_name}_{page_path.stem}",
                        "site": site_name,
                        "category": "pages",
                        "title": page_path.stem.replace("_", " ").replace("-", " "),
                        "source_url": current_url,
                        "file_path": str(page_path),
                        "content_hash": page_hash,
                    }
                )

                soup = BeautifulSoup(resp.text, "lxml")
                for tag in soup.find_all(["a", "link", "iframe"], href=True):
                    href = tag.get("href") or tag.get("src")
                    if not href or any(href.lower().startswith(p) for p in ["mailto:", "tel:", "javascript:", "#"]):
                        continue
                    clean_abs = self.clean_url(urllib.parse.urljoin(current_url, href))
                    p_abs = urllib.parse.urlparse(clean_abs)
                    ext_check = Path(p_abs.path).suffix.lower()
                    if p_abs.netloc in allowed_domains or (
                        ext_check in DOCUMENT_EXTENSIONS and any(dom in p_abs.netloc for dom in allowed_domains)
                    ):
                        if clean_abs not in visited_mem and (force_rescan or not self._is_url_visited(clean_abs)):
                            queue.append(clean_abs)

                for match in DOC_URL_PATTERN.findall(resp.text):
                    clean_doc = self.clean_url(urllib.parse.urljoin(current_url, match))
                    if clean_doc not in visited_mem and (force_rescan or not self._is_url_visited(clean_doc)):
                        queue.append(clean_doc)

                time.sleep(self.request_delay)
            except Exception:
                self._record_visited_url(current_url, site_name, 0, "", False, "")

        return {
            "site": site_name,
            "pages_saved": pages_saved,
            "documents_downloaded": docs_downloaded,
            "discovered_items": discovered_items,
        }

    def run(
        self,
        *,
        sites: Optional[List[str]] = None,
        custom_urls: Optional[List[Dict[str, Any]]] = None,
        max_pages_per_site: int = 100,
        force_rescan: bool = False,
    ) -> Dict[str, Any]:
        targets = []
        if custom_urls:
            targets.extend(custom_urls)
        else:
            selected = {s.lower() for s in sites} if sites else None
            for cfg in DEFAULT_SITES_CONFIG:
                if selected is None or cfg["name"] in selected:
                    targets.append(cfg)

        site_summaries = []
        all_discovered: List[Dict[str, Any]] = []
        for cfg in targets:
            res = self.crawl_site(cfg, max_pages=max_pages_per_site, force_rescan=force_rescan)
            all_discovered.extend(res.pop("discovered_items", []))
            site_summaries.append(res)

        return {
            "sites": site_summaries,
            "total_pages_saved": sum(s["pages_saved"] for s in site_summaries),
            "total_documents_downloaded": sum(s["documents_downloaded"] for s in site_summaries),
            "discovered_items": all_discovered,
        }
