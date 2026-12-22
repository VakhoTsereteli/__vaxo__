"""Lightweight async GIF search client supporting GIPHY (primary) and KLIPY (fallback)."""

from __future__ import annotations

import logging
import random
from collections import deque
from typing import Optional

import aiohttp

logger = logging.getLogger("yap-leaderboard-bot")

GIPHY_SEARCH_URL = "https://api.giphy.com/v1/gifs/search"
KLIPY_SEARCH_URL_TEMPLATE = "https://api.klipy.com/api/v1/{api_key}/gifs/search"


def extract_giphy_urls(payload: dict) -> list[str]:
    urls: list[str] = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        images = item.get("images") or {}
        original = images.get("original") or {}
        url = original.get("url") or item.get("url")
        if isinstance(url, str) and url.startswith("http"):
            urls.append(url)
    return urls


def extract_klipy_urls(payload: dict) -> list[str]:
    urls: list[str] = []
    outer = payload.get("data") or {}
    items = outer.get("data") if isinstance(outer, dict) else []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        file_obj = item.get("file") or {}
        gif_obj = file_obj.get("gif") or {}
        # Also support nested size keys (e.g. file.hd.gif.url or file.md.gif.url)
        url = gif_obj.get("url")
        if not url and isinstance(file_obj, dict):
            for size_key in ("hd", "md", "sm"):
                size_obj = file_obj.get(size_key)
                if isinstance(size_obj, dict) and isinstance(size_obj.get("gif"), dict):
                    url = size_obj["gif"].get("url")
                    if url:
                        break
        if not url:
            url = item.get("url")
        if isinstance(url, str) and url.startswith("http"):
            urls.append(url)
    return urls


class GifSearchClient:
    """Fetches real animated GIF URLs from GIPHY or KLIPY without repeating recent picks."""

    def __init__(
        self,
        giphy_api_key: str = "",
        klipy_api_key: str = "",
        rating: str = "pg-13",
        timeout_seconds: float = 12.0,
    ) -> None:
        self.giphy_api_key = giphy_api_key.strip()
        self.klipy_api_key = klipy_api_key.strip()
        self.rating = rating.strip() or "pg-13"
        self.timeout_seconds = timeout_seconds
        self._session: Optional[aiohttp.ClientSession] = None
        self._recent_urls: deque[str] = deque(maxlen=40)

    @property
    def is_configured(self) -> bool:
        return bool(self.giphy_api_key or self.klipy_api_key)

    @property
    def provider_name(self) -> str:
        if self.giphy_api_key:
            return "GIPHY"
        if self.klipy_api_key:
            return "KLIPY"
        return "none"

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    def _choose_fresh(self, urls: list[str]) -> Optional[str]:
        if not urls:
            return None
        top_pool = urls[:5]
        fresh = [u for u in top_pool if u not in self._recent_urls]
        chosen = random.choice(fresh if fresh else top_pool)
        self._recent_urls.append(chosen)
        return chosen

    async def search_gif(self, query: str) -> Optional[str]:
        cleaned = query.strip()
        if not cleaned or not self.is_configured:
            return None

        if self.giphy_api_key:
            urls = await self._search_giphy(cleaned)
            picked = self._choose_fresh(urls)
            if picked:
                return picked

        if self.klipy_api_key:
            urls = await self._search_klipy(cleaned)
            picked = self._choose_fresh(urls)
            if picked:
                return picked

        return None

    async def _search_giphy(self, query: str) -> list[str]:
        params = {
            "api_key": self.giphy_api_key,
            "q": query,
            "limit": "8",
            "rating": self.rating,
            "lang": "en",
        }
        try:
            session = await self._get_session()
            async with session.get(GIPHY_SEARCH_URL, params=params) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning("GIPHY API HTTP %d: %s", resp.status, body[:200])
                    return []
                data = await resp.json()
                return extract_giphy_urls(data)
        except Exception as exc:
            logger.warning("GIPHY API მოთხოვნა ვერ შესრულდა: %s", exc)
            return []

    async def _search_klipy(self, query: str) -> list[str]:
        url = KLIPY_SEARCH_URL_TEMPLATE.format(api_key=self.klipy_api_key)
        params = {
            "q": query,
            "per_page": "8",
            "content_filter": "medium",
        }
        try:
            session = await self._get_session()
            async with session.get(url, params=params) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning("KLIPY API HTTP %d: %s", resp.status, body[:200])
                    return []
                data = await resp.json()
                return extract_klipy_urls(data)
        except Exception as exc:
            logger.warning("KLIPY API მოთხოვნა ვერ შესრულდა: %s", exc)
            return []

