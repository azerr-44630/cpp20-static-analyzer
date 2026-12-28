"""Bounded public web lookup routed through the pinned safe HTTP client."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import quote

from core.safe_http import SafeHTTPError, safe_http_get


class _ResultTextParser(HTMLParser):
    HIDDEN = {"script", "style", "svg", "form"}
    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden_depth += 1
        elif self.hidden_depth == 0 and tag in self.BLOCK:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self.HIDDEN and self.hidden_depth:
            self.hidden_depth -= 1
        elif self.hidden_depth == 0 and tag in self.BLOCK:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.hidden_depth == 0:
            self.parts.append(data)

    def text(self):
        return re.sub(r"\s+", " ", " ".join("".join(self.parts).split())).strip()


class OnlineEngine:
    def fetch_web_data(self, query: str):
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            return "[WEB ERROR] Axtarış sorğusu boş və ya çox uzundur."
        try:
            url = f"https://html.duckduckgo.com/html/?q={quote(query)}"
            response = safe_http_get(
                url, timeout=5, max_bytes=1_000_000,
                allowed_hosts={"html.duckduckgo.com"},
            )
            if response.status_code != 200:
                return f"[WEB ERROR] Axtarış xidməti HTTP {response.status_code} qaytardı."
            parser = _ResultTextParser()
            parser.feed(response.text)
            clean_text = parser.text()
            for word in ("Submit", "Images not loading", "DuckDuckGo", "error-lite"):
                clean_text = clean_text.replace(word, "")
            clean_text = re.sub(r"\s+", " ", clean_text).strip()
            return clean_text[:300] + "..." if len(clean_text) > 300 else clean_text
        except (SafeHTTPError, OSError, ValueError) as exc:
            return f"[WEB ERROR] Təhlükəsiz web sorğusu rədd edildi və ya uğursuz oldu: {exc}"
