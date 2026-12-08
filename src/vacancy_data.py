"""Отбор ИТ-вакансий Ashby и подготовка строк датасета с годовыми вилками в долларах США."""

import math
import re


FIELDS = (
    "id", "company", "title", "location", "published", "first_seen_at",
    "salary_min", "salary_max",
)
IT_TITLE = re.compile(
    r"\b(?:software|backend|frontend|full[ -]?stack|developer|programmer|devops|devsecops|"
    r"site reliability|sre|machine learning|cybersecurity|data scien(?:ce|tist)|"
    r"data analy(?:st|tics)|systems? administrat(?:or|ion)|IT support)\b"
    r"|\b(?:platform|data|security|cloud|infrastructure|research|systems|solutions|QA|AI|ML)"
    r"\s+engineer(?:ing)?\b|\bengineer(?:ing)?\s*[,–-]\s*(?:software|infrastructure|data)\b",
    re.IGNORECASE,
)


def annual_range(job):
    compensation = job.get("compensation") or {}
    for item in compensation.get("summaryComponents") or []:
        if (item.get("compensationType"), item.get("currencyCode"), item.get("interval")) != (
            "Salary", "USD", "1 YEAR",
        ):
            continue
        low, high = item.get("minValue"), item.get("maxValue")
        if all(type(v) in (int, float) and math.isfinite(v) for v in (low, high)) and 0 < low < high:
            return low, high
    return None, None


def normalize(job, company, observed_at):
    title = " ".join((job.get("title") or "").split())
    if job.get("isListed") is not True or not IT_TITLE.search(title):
        return None
    low, high = annual_range(job)
    return {
        "id": job["jobUrl"], "company": company, "title": title,
        "location": " ".join((job.get("location") or "").split()),
        "published": job.get("publishedAt") or "", "first_seen_at": observed_at,
        "salary_min": str(low) if low is not None else "",
        "salary_max": str(high) if high is not None else "",
    }
