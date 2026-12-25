from __future__ import annotations

import os
from typing import Any

import httpx

from modelwatch.collectors.changelog import content_hash, parse_release_page
from modelwatch.collectors.mistral import parse_mistral_release_notes
from modelwatch.collectors.models_api import parse_models_payload
from modelwatch.domain import CollectionResult, SourceSpec


class SourceNotConfigured(RuntimeError):
    pass


def merge_url_params(url: str, params: dict[str, str]) -> httpx.URL:
    return httpx.URL(url).copy_merge_params(params)


class HttpCollector:
    def __init__(self, *, timeout: float, user_agent: str):
        self.timeout = timeout
        self.user_agent = user_agent

    async def collect(self, source: SourceSpec, state: dict[str, Any]) -> CollectionResult:
        headers = {"User-Agent": self.user_agent, "Accept": "application/json" if source.kind == "models_api" else "text/html"}
        params: dict[str, str] = {}
        if source.kind == "changelog":
            if state.get("etag"):
                headers["If-None-Match"] = state["etag"]
            if state.get("last_modified"):
                headers["If-Modified-Since"] = state["last_modified"]
        if source.credential_env:
            credential = os.getenv(source.credential_env, "").strip()
            if not credential:
                raise SourceNotConfigured(f"{source.credential_env} is not set")
            if source.auth == "bearer":
                headers["Authorization"] = f"Bearer {credential}"
            elif source.auth == "query_key":
                params["key"] = credential

        request_url = merge_url_params(source.url, params)
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            response = await client.get(request_url, headers=headers)
        if response.status_code == 304:
            return CollectionResult([], not_modified=True)
        response.raise_for_status()
        body = response.content
        body_hash = content_hash(body)
        if state.get("content_hash") == body_hash:
            return CollectionResult(
                [],
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
                content_hash=body_hash,
                not_modified=True,
            )
        if source.parser == "mistral":
            candidates = parse_mistral_release_notes(response.text, source)
        elif source.kind == "changelog":
            candidates = parse_release_page(response.text, source)
        else:
            candidates = parse_models_payload(response.json(), source)
        return CollectionResult(
            candidates,
            etag=response.headers.get("etag"),
            last_modified=response.headers.get("last-modified"),
            content_hash=body_hash,
        )
