# settings.py

# Basic Scrapy project settings
BOT_NAME = "fb_scraper"

SPIDER_MODULES = ["fb_scraper.spiders"]
NEWSPIDER_MODULE = "fb_scraper.spiders"

# Route requests through Zyte API
DOWNLOAD_HANDLERS = {
    "http": "scrapy_zyte_api.ScrapyZyteAPIDownloadHandler",
    "https": "scrapy_zyte_api.ScrapyZyteAPIDownloadHandler",
}

DOWNLOADER_MIDDLEWARES = {
    "scrapy_zyte_api.ScrapyZyteAPIDownloaderMiddleware": 1000,
}

REQUEST_FINGERPRINTER_CLASS = "scrapy_zyte_api.ScrapyZyteAPIRequestFingerprinter"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

# Read Zyte API key from environment or a local .env file.
import os
from pathlib import Path


def _load_env_file() -> None:
    search_paths = [
        Path(__file__).resolve().parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
    ]

    for env_path in search_paths:
        if not env_path.exists():
            continue

        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)

        if os.getenv("ZYTE_API_KEY"):
            break


_load_env_file()

ZYTE_API_KEY = os.getenv("ZYTE_API_KEY", "")