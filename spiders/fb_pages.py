import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit, urlunsplit

import scrapy

class FacebookPagesSpider(scrapy.Spider):
    name = "fb_pages"
    custom_settings = {
        # Stop the spider after 200 items are yielded.
        "CLOSESPIDER_ITEMCOUNT": 200,
        "DOWNLOAD_TIMEOUT": 180,
    }
    scroll_count = 25
    scroll_pause_ms = 3500
    
    # Your comprehensive list of target pages
    target_pages = [
        # Weather & Science Agencies
        {'name': 'PAG-ASA', 'url': 'https://www.facebook.com/PAGASA.DOST.GOV.PH'},
        {'name': 'NDRRMC', 'url': 'https://www.facebook.com/NDRRMCOfficial'},
        {'name': 'PHIVOLCS', 'url': 'https://www.facebook.com/PHIVOLCS'},
        {'name': 'Office of Civil Defense Philippines', 'url': 'https://www.facebook.com/civildefensePH'},
        {'name': 'DOST Philippines', 'url': 'https://www.facebook.com/DOSTph'},

        # National Government Agencies
        {'name': 'DILG Philippines', 'url': 'https://www.facebook.com/DILGPhilippines'},
        {'name': 'DSWD Philippines', 'url': 'https://www.facebook.com/dswdserves'},
        {'name': 'Department of Health Philippines', 'url': 'https://www.facebook.com/DOHgovph'},
        {'name': 'Philippine National Police', 'url': 'https://www.facebook.com/pnp.pio'},
        {'name': 'Armed Forces of the Philippines', 'url': 'https://www.facebook.com/AFPyoucanTRUST'},

        # Emergency & Rescue Organizations
        {'name': 'Philippine Coast Guard', 'url': 'https://www.facebook.com/PhilippineCoastGuard'},
        {'name': 'Philippine Navy', 'url': 'https://www.facebook.com/PhilippineNavy'},
        {'name': 'Philippine Air Force', 'url': 'https://www.facebook.com/PhilippineAirForce'},
        {'name': 'Philippine Red Cross', 'url': 'https://www.facebook.com/phredcross'},
        {'name': 'Bureau of Fire Protection', 'url': 'https://www.facebook.com/BFPHQ'},

        # Local Government Units (Laguna / CALABARZON)
        {'name': 'Municipal Government of Los Baños', 'url': 'https://www.facebook.com/MunicipalGovernmentOfLosBanos'},
        {'name': 'Laguna Provincial Government', 'url': 'https://www.facebook.com/LagunaProvincePH'},
        {'name': 'Calamba City Government', 'url': 'https://www.facebook.com/CalambaCityGovernment'},

        # Disaster Risk Reduction Offices (Localized)
        {'name': 'Laguna PDRRMO', 'url': 'https://www.facebook.com/LagunaPDRRMO'},
        {'name': 'Los Baños MDRRMO', 'url': 'https://www.facebook.com/MDRRMOLosBanos'},
        {'name': 'Calamba CDRRMO', 'url': 'https://www.facebook.com/CDRRMOCalamba'},
        
        # Local Representatives (Localized alerts)
        {'name': 'Sol Aragones', 'url': 'https://www.facebook.com/SolAragones'},
    ]

    def start_requests(self):
        # Loop through each dictionary in your target_pages list
        for page in self.target_pages:
            yield scrapy.Request(
                url=page['url'],
                meta={
                    # 1. Tell Zyte to render JavaScript and scroll for more loaded posts
                    "zyte_api": {
                        "browserHtml": True,
                        "actions": self._build_scroll_actions(),
                    },
                    # 2. Pass the custom name you provided so we can use it in the parse function
                    "custom_page_name": page['name'] 
                }
            )

    def parse(self, response):
        # Retrieve the custom name we passed through the meta dictionary
        page_name = response.meta.get("custom_page_name")
        seen_keys = set()

        # Primary extraction from article-like containers.
        posts = response.css(
            'div[role="article"], div[data-ad-preview="message"], '
            'div[data-pagelet^="FeedUnit_"], article'
        )
        for post in posts:
            clean_text = self._clean_selector_text(post)
            post_url = post.css(
                'a[href*="/posts/"]::attr(href), a[href*="/permalink/"]::attr(href), '
                'a[href*="story_fbid="]::attr(href), a[href*="/photo/"]::attr(href), '
                'a[href*="/watch/?v="]::attr(href)'
            ).get()
            normalized_post_url = self._normalize_facebook_url(response.urljoin(post_url)) if post_url else None
            post_id = self._extract_post_id(normalized_post_url or "")
            if not post_id:
                post_id = self._hash_fallback(page_name or "", normalized_post_url or "", clean_text)

            dedupe_key = post_id or normalized_post_url or clean_text
            if not clean_text or dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            yield self._to_supabase_post(self._build_scraped(page_name, response.url, clean_text, post_id, normalized_post_url))

        # Fallback extraction from direct post links when article containers are absent.
        anchors = response.css(
            'a[href*="/posts/"], a[href*="/permalink/"], a[href*="story_fbid="], '
            'a[href*="/photo/"], a[href*="/watch/?v="]'
        )
        for anchor in anchors:
            href = anchor.attrib.get('href')
            if not href:
                continue

            normalized_post_url = self._normalize_facebook_url(response.urljoin(href))
            post_id = self._extract_post_id(normalized_post_url)
            clean_text = self._extract_anchor_context_text(anchor)
            if not clean_text:
                clean_text = f"Facebook post from {page_name or 'Unknown'}"

            dedupe_key = post_id or normalized_post_url
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            if not post_id:
                post_id = self._hash_fallback(page_name or "", normalized_post_url, clean_text)
            yield self._to_supabase_post(self._build_scraped(page_name, response.url, clean_text, post_id, normalized_post_url))

    def _normalize_facebook_url(self, url: str) -> str:
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        keep = {}
        for key in ('story_fbid', 'id'):
            if key in query:
                keep[key] = query[key]
        clean_query = '&'.join([f"{k}={v[0]}" for k, v in keep.items()])
        return urlunsplit((parts.scheme, parts.netloc, parts.path, clean_query, ''))

    def _extract_post_id(self, url: str) -> str:
        if not url:
            return ''
        match = re.search(r'/posts/(\d+)', url)
        if match:
            return match.group(1)
        match = re.search(r'/permalink/(\d+)', url)
        if match:
            return match.group(1)
        match = re.search(r'story_fbid=(\d+)&id=(\d+)', url)
        if match:
            return f"{match.group(2)}_{match.group(1)}"
        return ''

    def _hash_fallback(self, page_name: str, url: str, text: str) -> str:
        raw = f"{page_name}|{url}|{text}".encode('utf-8')
        return hashlib.md5(raw).hexdigest()

    def _clean_selector_text(self, selector) -> str:
        texts = selector.css('::text').getall()
        return " ".join([t.strip() for t in texts if t and t.strip()])

    def _extract_anchor_context_text(self, anchor) -> str:
        candidates = [anchor]
        candidates.extend(anchor.xpath('ancestor::div[position()<=3]'))
        for candidate in candidates:
            text = self._clean_selector_text(candidate)
            if len(text) >= 30:
                return text
        return self._clean_selector_text(anchor)

    def _build_scraped(self, page_name: str, page_url: str, text: str, post_id: str, post_url: str | None) -> dict:
        return {
            'postId': post_id,
            'postUrl': post_url or page_url,
            'pageName': page_name or 'Unknown',
            'pageUrl': page_url,
            'text': text,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'likes': 0,
            'shares': 0,
            'comments': 0,
            'media': [],
            'userProfileImage': None,
        }

    def _to_supabase_post(self, scraped: dict) -> dict:
        text = scraped.get('text') or ''
        title = text[:100] + ('...' if len(text) > 100 else '')
        likes = int(scraped.get('likes') or 0)
        shares = int(scraped.get('shares') or 0)
        comments = int(scraped.get('comments') or 0)
        engagement_rate = 0
        if likes > 0:
            engagement_rate = round(((likes + shares + comments) / max(1, likes)) * 10000) / 10000

        now_iso = datetime.now(timezone.utc).isoformat()

        return {
            # Core post fields (posts table)
            'title': title or 'Facebook Post',
            'author': scraped.get('pageName') or 'Unknown',
            'author_image': scraped.get('userProfileImage'),
            'content': text or 'No text content',
            'post_text': text,
            'timestamp': scraped.get('timestamp') or now_iso,
            'likes': likes,
            'shares': shares,
            'comments': comments,
            'engagement_rate': engagement_rate,
            'status': 'verified',
            'category': 'General',
            'confidence': 100,
            'platform': 'Facebook',
            'url': scraped.get('postUrl'),
            'facebook_url': scraped.get('postUrl'),
            'facebook_post_id': scraped.get('postId'),
            'apify_source_id': scraped.get('postId'),
            'scrape_status': 'completed',
            'analysis_status': 'pending',
            'raw_scraped_data': scraped,
            'source_type': 'batch_scrape',
            'source_page': scraped.get('pageName'),
            'dataset_type': 'legitimate_source',
            'label': 'true',
            'scraped_at': now_iso,
        }

    def _build_scroll_actions(self):
        actions = [
            {"action": "waitForTimeout", "timeout": 5},
            {
                "action": "waitForSelector",
                "selector": {"type": "css", "value": "body", "state": "attached"},
                "timeout": 15,
            },
        ]
        for _ in range(self.scroll_count):
            actions.append({"action": "scrollBottom"})
            actions.append({"action": "waitForTimeout", "timeout": self.scroll_pause_ms / 1000})
        actions.append({"action": "waitForTimeout", "timeout": 5})
        return actions

    def closed(self, reason):
        # If we couldn't reach 200 items, surface that clearly in logs.
        item_count = 0
        if hasattr(self, "crawler") and self.crawler is not None:
            item_count = int(self.crawler.stats.get_value("item_scraped_count", 0) or 0)
        if item_count < 200:
            self.logger.error(
                "Only scraped %s items; need at least 200. Add more pages or enable pagination/scrolling.",
                item_count,
            )