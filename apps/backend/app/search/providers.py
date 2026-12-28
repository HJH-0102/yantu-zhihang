from abc import ABC,abstractmethod
from dataclasses import dataclass
from datetime import datetime,timezone
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlparse
from xml.etree import ElementTree

from bs4 import BeautifulSoup

import httpx
import re

from sqlalchemy import or_,select
from sqlalchemy.exc import DatabaseError, OperationalError
from sqlalchemy.orm import Session

from app.models import Document,DocumentChunk
from app.search.hybrid import hybrid_search_chunks


@dataclass
class SearchResult:
    title:str;url:str|None;excerpt:str;source_type:str;searched_at:str;official:bool;imported:bool
    source_id:int;page_number:int|None;heading_path:list[str]


OFFICIAL_SOURCE_HOSTS = {"moe.gov.cn", "chsi.com.cn", "neea.edu.cn"}
ACADEMIC_SOURCE_HOSTS = {"pintia.cn", "openjudge.cn"}


def _clean_local_excerpt(value: str) -> str:
    value = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"<[^>]+>", "", value)
    value = re.sub(r'^\s*(?:===|!!!|///).*$', "", value, flags=re.M)
    value = re.sub(r'^\s*>\s*本节来源：.*$', "", value, flags=re.M)
    value = value.replace("**", "").replace("`", "")
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def source_authority(url: str) -> tuple[bool, bool, str]:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    official = host.endswith(".gov.cn") or host.endswith(".edu.cn") or any(
        host == item or host.endswith(f".{item}") for item in OFFICIAL_SOURCE_HOSTS
    )
    academic = official or any(host == item or host.endswith(f".{item}") for item in ACADEMIC_SOURCE_HOSTS)
    return official, academic, host


class SearchProvider(ABC):
    @abstractmethod
    async def search(self,query:str,limit:int=5)->list[SearchResult]:...


class LocalSearchProvider(SearchProvider):
    def __init__(self,db:Session,course_id:int|None=None):self.db=db;self.course_id=course_id
    async def search(self,query:str,limit:int=5)->list[SearchResult]:
        terms=[term for term in re.split(r"[\s，。！？：；、,.!?:;（）()]+",query) if len(term)>=2][:8] or [query]
        ranked_rows: list[tuple[DocumentChunk,Document,float]] = []
        try:
            ranked_rows = hybrid_search_chunks(
                self.db, query, course_id=self.course_id, limit=min(160, limit * 16)
            )
        except (DatabaseError, OperationalError):
            # Older SQLite builds may not include FTS5. Keep local materials usable.
            ranked_rows = []
        if not ranked_rows:
            conditions=[DocumentChunk.text.contains(term) for term in terms]
            statement=select(DocumentChunk,Document).join(Document,Document.id==DocumentChunk.document_id).where(or_(*conditions))
            if self.course_id is not None:statement=statement.where(Document.course_id==self.course_id)
            ranked_rows=[(*row,0.0) for row in self.db.execute(statement.limit(min(100,limit*12))).all()]
        def relevance(row:tuple[DocumentChunk,Document,float])->float:
            chunk,_,retrieval_score=row;heading=" ".join(chunk.heading_path_json);text=chunk.text
            score=sum(8 for term in terms if term in heading)+sum(2 for term in terms if term in text)
            if "检索索引" in heading:score-=4
            return score + max(0.0, retrieval_score * 1000)
        candidates=sorted(ranked_rows,key=relevance,reverse=True)
        rows=[];per_document:dict[int,int]={}
        for chunk,document,_ in candidates:
            count=per_document.get(document.id,0)
            if count>=2:continue
            per_document[document.id]=count+1;rows.append((chunk,document))
            if len(rows)>=limit:break
        now=datetime.now(timezone.utc).isoformat()
        return [SearchResult(title=document.title,url=str(document.metadata_json.get("source_url") or "") or None,excerpt=_clean_local_excerpt(chunk.text)[:600],source_type="local_knowledge_base",searched_at=now,official=False,imported=True,source_id=document.id,page_number=chunk.page_number,heading_path=chunk.heading_path_json) for chunk,document in rows]


class MockSearchProvider(SearchProvider):
    async def search(self,query:str,limit:int=5)->list[SearchResult]:
        now=datetime.now(timezone.utc).isoformat()
        return [SearchResult(title="本地检索结果",url=None,excerpt=f"关于“{query}”的本地搜索摘要。",source_type="mock_search",searched_at=now,official=False,imported=False,source_id=0,page_number=None,heading_path=[])][:limit]


class OptionalExternalSearchProvider(SearchProvider):
    async def search(self,query:str,limit:int=5)->list[SearchResult]:
        raise RuntimeError("外部 Search Provider 尚未配置")


class BingRssSearchProvider(SearchProvider):
    """Keyless web search used by the local desktop client.

    This provider only discovers pages. Intent-aware source review belongs to
    the calling service so useful learning sources are not discarded early.
    """

    endpoint = "https://www.bing.com/search"

    async def search(self, query: str, limit: int = 8) -> list[SearchResult]:
        url = f"{self.endpoint}?q={quote_plus(query)}&format=rss"
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            headers={"User-Agent": "YanTuAI/1.0 (+local desktop research client)"},
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
        root = ElementTree.fromstring(response.content)
        now = datetime.now(timezone.utc).isoformat()
        results: list[SearchResult] = []
        for item in root.findall("./channel/item"):
            title = unescape(item.findtext("title", default="")).strip()
            item_url = item.findtext("link", default="").strip()
            excerpt = unescape(item.findtext("description", default="")).strip()
            if not item_url:
                continue
            official, academic, _ = source_authority(item_url)
            results.append(SearchResult(
                title=title or item_url,
                url=item_url,
                excerpt=excerpt[:1800],
                source_type="official_web" if official else "academic_web" if academic else "open_web",
                searched_at=now,
                official=official,
                imported=False,
                source_id=0,
                page_number=None,
                heading_path=[],
            ))
            if len(results) >= limit:
                break
        return results


class BaiduSearchProvider(SearchProvider):
    """Best-effort Baidu discovery.

    Baidu may return a verification page for automated requests. The caller
    runs other providers concurrently, so verification never blocks search.
    """

    endpoint = "https://m.baidu.com/s"

    async def search(self, query: str, limit: int = 8) -> list[SearchResult]:
        async with httpx.AsyncClient(
            timeout=12,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/121 Mobile Safari/537.36"},
        ) as client:
            response = await client.get(self.endpoint, params={"word": query})
            response.raise_for_status()
        if "百度安全验证" in response.text[:10000] or "wappass.baidu.com" in str(response.url):
            raise RuntimeError("Baidu verification required")
        soup = BeautifulSoup(response.text, "html.parser")
        now = datetime.now(timezone.utc).isoformat()
        results: list[SearchResult] = []
        for block in soup.select(".c-result, .result, [data-module='abstract']"):
            link = block.select_one("h3 a[href], a[href]")
            if not link:
                continue
            item_url = str(block.get("mu") or link.get("mu") or link.get("href") or "")
            if not item_url.startswith("http") or "baidu.com/link" in item_url:
                continue
            official, academic, _ = source_authority(item_url)
            title = " ".join(link.get_text(" ", strip=True).split())
            excerpt = " ".join(block.get_text(" ", strip=True).split())
            results.append(SearchResult(
                title=title or item_url,
                url=item_url,
                excerpt=excerpt[:1800],
                source_type="official_web" if official else "academic_web" if academic else "open_web",
                searched_at=now,
                official=official,
                imported=False,
                source_id=0,
                page_number=None,
                heading_path=[],
            ))
            if len(results) >= limit:
                break
        return results


class _SogouResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.depth = 0
        self.capture = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        classes = values.get("class", "").split()
        if tag == "div" and "vrwrap" in classes and self.current is None:
            self.current = {"title": "", "url": "", "excerpt": ""}
            self.depth = 1
            return
        if self.current is None:
            return
        if tag == "div":
            self.depth += 1
            if values.get("id", "").startswith("cacheresult_summary_"):
                self.capture = "excerpt"
            if values.get("data-url", "").startswith("http"):
                self.current["url"] = values["data-url"]
        elif tag == "h3" and "vr-title" in classes:
            self.capture = "title"

    def handle_endtag(self, tag: str) -> None:
        if self.current is None:
            return
        if tag == "h3" and self.capture == "title":
            self.capture = ""
        if tag == "div":
            self.depth -= 1
            if self.capture == "excerpt":
                self.capture = ""
            if self.depth == 0:
                if self.current["url"]:
                    self.results.append(self.current)
                self.current = None

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.capture:
            self.current[self.capture] += data


class SogouSearchProvider(SearchProvider):
    endpoint = "https://www.sogou.com/web"

    async def search(self, query: str, limit: int = 8) -> list[SearchResult]:
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) YanTuAI/1.0"},
        ) as client:
            response = await client.get(self.endpoint, params={"query": query})
            response.raise_for_status()
        parser = _SogouResultParser()
        parser.feed(response.text)
        now = datetime.now(timezone.utc).isoformat()
        results: list[SearchResult] = []
        for item in parser.results:
            official, academic, _ = source_authority(item["url"])
            results.append(SearchResult(
                title=" ".join(item["title"].split())[:300],
                url=item["url"],
                excerpt=" ".join(item["excerpt"].split())[:1800],
                source_type="official_web" if official else "academic_web" if academic else "open_web",
                searched_at=now,
                official=official,
                imported=False,
                source_id=0,
                page_number=None,
                heading_path=[],
            ))
            if len(results) >= limit:
                break
        return results


class _SoResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.capture = ""
        self.li_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        classes = values.get("class", "").split()
        if tag == "li" and "res-list" in classes and self.current is None:
            self.current = {"title": "", "url": "", "excerpt": ""}
            self.li_depth = 1
            return
        if self.current is None:
            return
        if tag == "li":
            self.li_depth += 1
        elif tag == "a" and values.get("data-mdurl", "").startswith("http") and not self.current["url"]:
            self.current["url"] = values["data-mdurl"]
            self.capture = "title"
        elif tag == "p" and "res-desc" in classes:
            self.capture = "excerpt"

    def handle_endtag(self, tag: str) -> None:
        if self.current is None:
            return
        if tag in {"a", "p"}:
            self.capture = ""
        if tag == "li":
            self.li_depth -= 1
            if self.li_depth == 0:
                if self.current["url"]:
                    self.results.append(self.current)
                self.current = None

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.capture:
            self.current[self.capture] += data


class SoSearchProvider(SearchProvider):
    endpoint = "https://www.so.com/s"

    async def search(self, query: str, limit: int = 8) -> list[SearchResult]:
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            response = await client.get(self.endpoint, params={"q": query})
            response.raise_for_status()
        parser = _SoResultParser()
        parser.feed(response.text)
        now = datetime.now(timezone.utc).isoformat()
        results: list[SearchResult] = []
        for item in parser.results:
            official, academic, _ = source_authority(item["url"])
            results.append(SearchResult(
                title=" ".join(item["title"].split())[:300],
                url=item["url"],
                excerpt=" ".join(item["excerpt"].split())[:1800],
                source_type="official_web" if official else "academic_web" if academic else "open_web",
                searched_at=now,
                official=official,
                imported=False,
                source_id=0,
                page_number=None,
                heading_path=[],
            ))
            if len(results) >= limit:
                break
        return results
