from typing import Any
import httpx

from app.utils.retry import retry_async


async def search_europe_pmc(query: str, limit: int = 8) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []

    async def _fetch() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": q, "format": "json", "resultType": "core", "pageSize": limit},
            )
            resp.raise_for_status()
            results = resp.json().get("resultList", {}).get("result", [])
            papers: list[dict[str, Any]] = []
            for item in results:
                author_str = item.get("authorString") or ""
                authors = [a.strip() for a in author_str.split(",") if a.strip()]
                doi = item.get("doi")
                pmid = item.get("pmid")
                source_url = (
                    f"https://doi.org/{doi}"
                    if doi
                    else (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else None)
                )
                year_raw = item.get("pubYear")
                pub_year = int(year_raw) if year_raw and str(year_raw).isdigit() else None
                papers.append({
                    "title": item.get("title") or "Untitled publication",
                    "authors": authors,
                    "doi": doi,
                    "source_url": source_url,
                    "abstract": item.get("abstractText") or "",
                    "publication_year": pub_year,
                })
            return papers

    return await retry_async(_fetch, attempts=3, base_delay_sec=0.5)
