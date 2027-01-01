import json
import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Optional
from collections import defaultdict

import requests

from app.rate_limiter import _create_redis_client

OPENLIBRARY_URL = "https://openlibrary.org"
CACHE_TTL = 7 * 24 * 3600  # 7 days
CACHE_PREFIX = "bookmeta:"

logger = logging.getLogger("app-log")

# Shared session for connection reuse
_session = requests.Session()


@dataclass(frozen=True)
class FilteredSubjects:
    subjects: frozenset = frozenset({
        "fiction",
        "juvenile fiction",
    })
    characters: frozenset = frozenset({
        ":",
    })


class OpenLibraryProvider:
    _redis = None
    _redis_initialized = False

    @classmethod
    def _get_redis(cls):
        if not cls._redis_initialized:
            cls._redis = _create_redis_client()
            cls._redis_initialized = True
        return cls._redis

    @staticmethod
    def _cache_key(isbn: str) -> str:
        return f"{CACHE_PREFIX}{isbn}"

    @staticmethod
    def _get_cached(isbn: str) -> Optional[dict]:
        redis = OpenLibraryProvider._get_redis()
        if not redis:
            return None
        try:
            raw = redis.get(OpenLibraryProvider._cache_key(isbn))
            if raw:
                return json.loads(raw)
        except Exception as e:
            logger.warning(f"Cache read error for {isbn}: {e}")
        return None

    @staticmethod
    def _set_cached(isbn: str, data: dict):
        redis = OpenLibraryProvider._get_redis()
        if not redis:
            return
        try:
            redis.setex(OpenLibraryProvider._cache_key(isbn), CACHE_TTL, json.dumps(data))
        except Exception as e:
            logger.warning(f"Cache write error for {isbn}: {e}")

    @staticmethod
    def get_title_and_authors(isbn: str) -> tuple[str, list[str]]:
        # Check cache first
        cached = OpenLibraryProvider._get_cached(isbn)
        if cached and "title" in cached:
            return cached["title"], cached.get("authors", [])

        try:
            resp = _session.get(
                f"{OPENLIBRARY_URL}/api/books",
                params={
                    "bibkeys": f"ISBN:{isbn}",
                    "format": "json",
                    "jscmd": "data",
                },
                timeout=5.0,
            )
            resp.raise_for_status()
            isbn_data = resp.json().get(f"ISBN:{isbn}", {})
            title = isbn_data.get("title", "")
            authors = [author["name"] for author in isbn_data.get("authors", [])]

            # Cache the result
            OpenLibraryProvider._set_cached(isbn, {"title": title, "authors": authors})
            return title, authors
        except Exception as e:
            logger.warning(f"OpenLibrary get_title_and_authors failed for {isbn}: {e}")
            return "", []

    @staticmethod
    async def get_title_and_authors_async(isbn: str) -> tuple[str, list[str]]:
        return await asyncio.to_thread(OpenLibraryProvider.get_title_and_authors, isbn)

    def fetch(self, isbns: list) -> dict[str, list[str]]:
        unique_isbns = list(set(isbns))
        isbn_metadata = {}

        # Check cache for each ISBN first
        uncached_isbns = []
        for isbn in unique_isbns:
            cached = OpenLibraryProvider._get_cached(isbn)
            if cached and "metadata" in cached:
                isbn_metadata[isbn] = cached["metadata"]
            else:
                uncached_isbns.append(isbn)
                isbn_metadata[isbn] = []

        if not uncached_isbns:
            return isbn_metadata

        # Fetch from OpenLibrary for uncached ISBNs
        try:
            resp_isbn = _session.get(
                f"{OPENLIBRARY_URL}/api/books",
                params={
                    "bibkeys": ",".join(f"ISBN:{isbn}" for isbn in uncached_isbns),
                    "format": "json",
                    "jscmd": "data",
                },
                timeout=5.0,
            )
            resp_isbn.raise_for_status()
            data = resp_isbn.json()

            for isbn in uncached_isbns:
                openlibrary_identifiers = (
                    data.get(f"ISBN:{isbn}", {})
                    .get("identifiers", {})
                    .get("openlibrary", [])
                )
                if not openlibrary_identifiers or len(openlibrary_identifiers) <= 0:
                    OpenLibraryProvider._set_cached(isbn, {"metadata": []})
                    continue

                relevant_strings = []
                for identifier in openlibrary_identifiers:
                    try:
                        resp_identifier = _session.get(
                            f"{OPENLIBRARY_URL}/books/{identifier}.json",
                            timeout=5.0,
                        )
                        resp_identifier.raise_for_status()

                        works = resp_identifier.json().get("works", [])
                        if not works or len(works) <= 0:
                            continue
                        for work in works:
                            work_key = work.get("key")
                            if not work_key:
                                continue

                            work_key_url = f"{OPENLIBRARY_URL}/{work_key}.json"
                            resp_work_key = _session.get(work_key_url, timeout=5.0)
                            resp_work_key.raise_for_status()
                            resp_work_key_json = resp_work_key.json()

                            subjects = [subj for subj in resp_work_key_json.get("subjects", [])]
                            cleaned: list[str] = []
                            for subject in subjects:
                                if not subject:
                                    continue
                                normalized = subject.lower().strip()
                                if normalized in FilteredSubjects.subjects:
                                    continue
                                if any(char in normalized for char in FilteredSubjects.characters):
                                    continue
                                cleaned.append(normalized)
                            relevant_strings.extend(cleaned)

                            if (description_value := resp_work_key_json.get("description")):
                                if isinstance(description_value, str):
                                    relevant_strings.append(description_value)
                                elif isinstance(description_value, dict):
                                    if "value" not in description_value:
                                        raise Exception(f"ISBN {isbn} with work {work_key_url} has a dict for description but it does not contain the property value")
                                    relevant_strings.append(description_value.get("value"))
                                else:
                                    raise Exception(f"ISBN {isbn} with work {work_key_url} has unknown type for description")
                    except Exception as e:
                        logger.warning(f"OpenLibrary fetch error for {isbn}: {e}")

                relevant_strings = list(set(relevant_strings))
                isbn_metadata[isbn] = relevant_strings
                OpenLibraryProvider._set_cached(isbn, {"metadata": relevant_strings})

        except Exception as e:
            logger.warning(f"OpenLibrary fetch failed: {e}")

        return isbn_metadata

    async def fetch_async(self, isbns: list) -> dict[str, list[str]]:
        return await asyncio.to_thread(self.fetch, isbns)