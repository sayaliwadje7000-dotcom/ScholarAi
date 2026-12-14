from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from html import unescape
from typing import Any

import httpx

from app.core.opportunity_provider_config import OpportunityProviderSettings
from app.integrations.opportunities.base import BaseOpportunityProvider
from app.integrations.opportunities.exceptions import OpportunityProviderResponseError


class JobicyProvider(BaseOpportunityProvider):
    """Public remote jobs feed; cached for one hour per provider instance."""

    provider_name = "jobicy"
    BASE_URL = "https://jobicy.com/api/jobs"
    CACHE_SECONDS = 3600
    TECH_SKILLS = {
        "python", "java", "javascript", "typescript", "react", "angular",
        "vue", "node", "sql", "postgres", "postgresql", "mysql", "aws",
        "azure", "gcp", "docker", "kubernetes", "linux", "go", "golang",
        "rust", "ruby", "django", "fastapi", "flask", "git", "c++", "c#",
    }

    def __init__(self, client: httpx.AsyncClient, settings: OpportunityProviderSettings):
        super().__init__(client=client, settings=settings)
        self._feed_cache: tuple[float, list[dict[str, Any]]] | None = None

    async def search(self, query: str, limit: int = 10, **filters) -> list[dict[str, Any]]:
        terms = [term for term in re.findall(r"[a-z0-9]+", query.casefold()) if len(term) > 2]
        if not terms:
            return []
        now = time.monotonic()
        if self._feed_cache and now - self._feed_cache[0] < self.CACHE_SECONDS:
            records = self._feed_cache[1]
        else:
            payload = await self._request_json(
                "GET",
                self.BASE_URL,
                params={"count": 50},
            )
            jobs = payload.get("jobs")
            if not isinstance(jobs, list):
                raise OpportunityProviderResponseError("Jobicy response does not contain a jobs array.")

            records = []
            for job in jobs:
                if not isinstance(job, dict):
                    continue
                title = str(job.get("jobTitle") or "").strip()
                url = str(job.get("url") or "").strip()
                if not title or not url.startswith(("https://", "http://")):
                    continue
                geo = str(job.get("jobGeo") or "Remote").strip()
                job_type_value = job.get("jobType") or job.get("jobTypeSlugs") or []
                job_type = (
                    " ".join(map(str, job_type_value))
                    if isinstance(job_type_value, list)
                    else str(job_type_value).strip()
                )
                published = self._date(job.get("pubDate"))
                raw_description = str(
                    job.get("jobDescription") or job.get("jobExcerpt") or ""
                )
                description = unescape(
                    re.sub(r"<[^>]+>", " ", raw_description)
                )
                industry = job.get("jobIndustry") or []
                industry = (
                    " ".join(map(str, industry))
                    if isinstance(industry, list)
                    else str(industry)
                )
                records.append({
                    "provider": self.provider_name,
                    "external_id": str(job.get("id") or url),
                    "title": title,
                    "description": description[:10000] or None,
                    "opportunity_type": "internship" if "intern" in job_type.casefold() else "other",
                    "organizer": str(job.get("companyName") or "").strip() or None,
                    "official_url": url,
                    "source_url": url,
                    "application_url": url,
                    "location": geo[:255] or "Remote",
                    "is_remote": True,
                    # The deadline evaluator accepts lifecycle states
                    # only, whereas OpportunityCreate defaults to discovered.
                    "status": "unknown",
                    "published_at": published,
                    "registration_deadline": self._date(job.get("expiryDate")),
                    "opportunity_metadata": {
                        "job_type": job_type,
                        "industry": industry,
                        "source": "Jobicy",
                        "salary_min": job.get("annualSalaryMin"),
                        "salary_max": job.get("annualSalaryMax"),
                        "salary_currency": job.get("salaryCurrency"),
                    },
                })
            self._feed_cache = (now, records)

        direct_matches = []
        skill_matches = []
        for record in records:
            role_terms = set(re.findall(r"[a-z0-9+#]+", " ".join((
                record["title"],
                str(record.get("opportunity_metadata", {}).get("industry") or ""),
                str(record.get("opportunity_metadata", {}).get("job_type") or ""),
            )).casefold()))
            if set(terms).issubset(role_terms):
                direct_matches.append(record)
                continue

            # Skills often appear in requirements rather than job titles.
            # Search descriptions as a fallback only for an exact, known skill.
            if len(set(terms)) == 1 and terms[0] in self.TECH_SKILLS:
                description_terms = set(re.findall(
                    r"[a-z0-9+#]+",
                    str(record.get("description") or "").casefold(),
                ))
                if terms[0] in description_terms:
                    skill_matches.append(record)

        matches = direct_matches or skill_matches
        return matches[:min(limit, self.settings.max_results_per_provider)]

    @staticmethod
    def _date(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
        except ValueError:
            return None

