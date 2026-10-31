"""Check knowledge resources against their source pages.

Read-only by design: it fetches each resource's ``source_url``, reports what
the page says about when it was last updated or reviewed (and by whom, if
published), and flags resources a person should look at again. It never
edits resource files and never approves anything.

    python -m backend.knowledge.source_check resources
    python -m backend.knowledge.source_check resources --json report.json

Exit status is 1 when any resource needs attention, so it can run on a schedule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from .ingestion import PUBLISHERS_FILE_NAME, resource_files
from .models import KnowledgeResourceInput

# Some sites (CDC) block clients that pretend to be a browser but allow an
# honestly named one, so identify the checker plainly.
USER_AGENT = "PersonaBot-source-check/1.0 (read-only knowledge source review)"

# ---------------------------------------------------------------- dates


@dataclass(frozen=True)
class PartialDate:
    """A date known to year, month or day precision ("2016-09" is a month)."""

    year: int
    month: int | None = None
    day: int | None = None

    def __str__(self) -> str:
        parts = [f"{self.year:04d}"]
        if self.month:
            parts.append(f"{self.month:02d}")
            if self.day:
                parts.append(f"{self.day:02d}")
        return "-".join(parts)

    def _key(self, precision: int) -> tuple[int, ...]:
        return (self.year, self.month or 0, self.day or 0)[:precision]

    def _precision(self) -> int:
        return 3 if self.day else 2 if self.month else 1

    def is_after(self, other: "PartialDate") -> bool:
        """Later than ``other`` at the precision both dates share."""
        precision = min(self._precision(), other._precision())
        return self._key(precision) > other._key(precision)


_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
            ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
            ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}
_MONTH_NAME = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
# "December 4, 2025", "Dec. 4, 2025", "September 2016", "2025-12-04", "2016-09"
DATE_PATTERN = (
    rf"(?:{_MONTH_NAME}\.?\s+(?:\d{{1,2}},?\s+)?\d{{4}}"
    r"|\d{4}-\d{2}(?:-\d{2})?"
    r"|\d{1,2}/\d{1,2}/\d{4})"  # U.S. "03/02/2026" (month first), as on acl.gov
)


def parse_date(text: str | None) -> PartialDate | None:
    if not text:
        return None
    text = text.strip()
    m = re.match(r"(?:D:)?(\d{4})(\d{2})(\d{2})\d*", text)  # PDF "D:20260106215131"
    if m and not re.match(r"\d{4}-", text):
        return PartialDate(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)  # U.S. month/day/year
    if m:
        return PartialDate(int(m[3]), int(m[1]), int(m[2]))
    m = re.match(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", text)  # ISO, possibly with a time
    if m:
        return PartialDate(int(m[1]), int(m[2]) if m[2] else None, int(m[3]) if m[3] else None)
    m = re.match(rf"({_MONTH_NAME})\.?\s+(?:(\d{{1,2}}),?\s+)?(\d{{4}})", text, re.I)
    if m:
        return PartialDate(int(m[3]), _MONTHS[m[1].lower()], int(m[2]) if m[2] else None)
    return None


# ---------------------------------------------------------------- page facts


@dataclass
class PageFacts:
    """What a source page says about itself. Each date notes where it came from."""

    kind: str = "html"
    updated: str | None = None
    updated_from: str | None = None
    reviewed: str | None = None
    reviewed_from: str | None = None
    # Machine-readable "modified" date (schema.org dateModified and similar).
    # Content-management systems often bump it when a site is re-saved, so a
    # date the page states to readers takes precedence over it.
    modified: str | None = None
    modified_from: str | None = None
    published: str | None = None
    reviewer: str | None = None
    review_statement: str | None = None
    fingerprint: str | None = None  # sha256 of a PDF's bytes

    @property
    def stated_date(self) -> PartialDate | None:
        """The date the page shows readers: "updated" if stated, else "reviewed"."""
        return parse_date(self.updated) or parse_date(self.reviewed)

    @property
    def change_date(self) -> PartialDate | None:
        """The best evidence of when the content last changed."""
        return self.stated_date or parse_date(self.modified)


# Content dates only. Technical timestamps (og:updated_time, DC.date,
# cdc:last_published) change when a page is re-published without edits.
_UPDATED_META = ("cdc:last_updated",)
_MODIFIED_META = ("datemodified", "article:modified_time", "dcterms.modified")
_REVIEWED_META = ("cdc:last_reviewed", "lastreviewed")
_PUBLISHED_META = ("cdc:first_published", "datepublished", "article:published_time")


def _meta_tags(html: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        name = re.search(r'\b(?:name|property|itemprop)\s*=\s*"([^"]+)"', tag, re.I)
        content = re.search(r'\bcontent\s*=\s*"([^"]*)"', tag, re.I)
        if name and content:
            tags.setdefault(name.group(1).strip().lower(), content.group(1).strip())
    return tags


def _json_ld(html: str) -> list[dict]:
    found: list[dict] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for block in re.findall(
        r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I
    ):
        try:
            walk(json.loads(block))
        except json.JSONDecodeError:
            continue
    return found


def _visible_text(html: str) -> str:
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def _person_name(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("name")
    if isinstance(value, list) and value:
        names = [n for n in (_person_name(v) for v in value) if n]
        return ", ".join(names) or None
    return None


def extract_html_facts(html: str) -> PageFacts:
    facts = PageFacts(kind="html")
    meta = _meta_tags(html)
    ld = _json_ld(html)
    text = _visible_text(html)

    def first_meta(keys: tuple[str, ...]) -> tuple[str | None, str | None]:
        for key in keys:
            if parse_date(meta.get(key)):
                return meta[key], f"meta {key}"
        return None, None

    def first_ld(key: str) -> tuple[str | None, str | None]:
        for node in ld:
            if parse_date(node.get(key) if isinstance(node.get(key), str) else None):
                return node[key], f"schema.org {key}"
        return None, None

    def from_text(words: str) -> tuple[str | None, str | None]:
        m = re.search(rf"\b{words}(?:\s+on)?\s*:?\s*({DATE_PATTERN})", text, re.I)
        return (m.group(1), f'page text "{m.group(0)}"') if m else (None, None)

    for value, source in (
        first_meta(_UPDATED_META),
        from_text(r"(?:last\s+(?:updated?|modified)|content\s+current\s+as\s+of)"),  # FDA: "Content current as of"
    ):
        if value:
            facts.updated, facts.updated_from = value, source
            break
    for value, source in (first_meta(_REVIEWED_META), first_ld("lastReviewed"), from_text(r"last\s+reviewed")):
        if value:
            facts.reviewed, facts.reviewed_from = value, source
            break
    for value, source in (first_meta(_MODIFIED_META), first_ld("dateModified")):
        if value:
            facts.modified, facts.modified_from = value, source
            break
    facts.published = first_meta(_PUBLISHED_META)[0] or first_ld("datePublished")[0]

    for node in ld:
        name = _person_name(node.get("reviewedBy"))
        if name:
            facts.reviewer = name
            break
    if not facts.reviewer:
        m = re.search(r"\bMedically reviewed by\s+([A-Z][^.;|]{2,80}?)(?=\s*(?:\.|;|\||$|Medically|Written))", text, re.I)
        if m:
            facts.reviewer = m.group(1).strip(" ,")
    m = re.search(r"[^.]{0,160}\breviewed by\b[^.]{0,160}\.", text, re.I)
    if m and "medically reviewed by" not in m.group(0).lower():
        facts.review_statement = m.group(0).strip()
    return facts


def extract_pdf_facts(data: bytes) -> PageFacts:
    facts = PageFacts(kind="pdf", fingerprint=hashlib.sha256(data).hexdigest())
    # Incremental saves leave several /ModDate entries; the latest one counts.
    mod_dates = sorted(re.findall(rb"/ModDate\s*\(D:(\d{8,14})", data))
    if mod_dates:
        facts.updated = mod_dates[-1].decode()
        facts.updated_from = "PDF /ModDate"
    created = re.findall(rb"/CreationDate\s*\(D:(\d{8,14})", data)
    if created:
        facts.published = sorted(created)[0].decode()
    return facts


# ---------------------------------------------------------------- fetching


@dataclass
class FetchResult:
    status: int | None
    final_url: str
    content_type: str = ""
    body: bytes = b""
    error: str | None = None


Fetcher = Callable[[str], FetchResult]


def http_fetcher(timeout: float = 30.0) -> Fetcher:
    import httpx

    client = httpx.Client(
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=timeout,
    )

    def fetch(url: str) -> FetchResult:
        try:
            response = client.get(url)
        except httpx.HTTPError as exc:
            return FetchResult(status=None, final_url=url, error=f"{type(exc).__name__}: {exc}")
        return FetchResult(
            status=response.status_code,
            final_url=str(response.url),
            content_type=response.headers.get("content-type", ""),
            body=response.content,
        )

    return fetch


# ---------------------------------------------------------------- publishers


def load_publishers(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("publishers", [])


def find_publisher(url: str, publishers: list[dict]) -> dict | None:
    host = (urlparse(url).hostname or "").lower()
    for publisher in publishers:
        for domain in publisher.get("domains", []):
            if host == domain or host.endswith("." + domain):
                return publisher
    return None


# ---------------------------------------------------------------- checking


@dataclass
class Finding:
    level: str  # "attention" (a person should look) or "info"
    code: str
    message: str


@dataclass
class ResourceReport:
    file: str
    external_id: str
    status: str
    source_url: str
    http_status: int | None = None
    page: PageFacts | None = None
    publisher: str | None = None
    findings: list[Finding] = field(default_factory=list)

    @property
    def needs_attention(self) -> bool:
        return any(f.level == "attention" for f in self.findings)


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value


def check_resource(
    resource: KnowledgeResourceInput,
    *,
    file: str,
    fetch: Fetcher,
    publishers: list[dict],
    today: date,
) -> ResourceReport:
    report = ResourceReport(
        file=file,
        external_id=resource.external_id,
        status=resource.status,
        source_url=str(resource.source_url),
    )
    add = lambda level, code, message: report.findings.append(Finding(level, code, message))  # noqa: E731
    approved = resource.status == "approved"

    # Review bookkeeping in the resource file itself.
    if not approved:
        add("info", "NOT_APPROVED", f'Status is "{resource.status}": /chat does not use it until a person approves it.')
    else:
        missing = [
            name
            for name in ("reviewed_by", "reviewed_at", "review_due_at")
            if not getattr(resource, name)
        ]
        if missing:
            add("attention", "REVIEW_INCOMPLETE", f"Approved but missing {', '.join(missing)}.")
        due = _as_date(resource.review_due_at)
        if due and due < today:
            add("attention", "REVIEW_OVERDUE", f"Review was due {due}; search already ignores it.")

    # Publisher allowlist.
    publisher = find_publisher(report.source_url, publishers)
    if publisher is None:
        add("attention", "PUBLISHER_NOT_LISTED", "The source's website is not in publishers.json, so nobody has checked who runs and funds it.")
    else:
        report.publisher = publisher.get("name")
        check_due = parse_date(publisher.get("check_due_at"))
        if not publisher.get("checked_at"):
            add("attention", "PUBLISHER_UNCHECKED", f'A person has not yet checked "{report.publisher}" in publishers.json.')
        elif check_due and not check_due.is_after(PartialDate(today.year, today.month, today.day)):
            add("attention", "PUBLISHER_UNCHECKED", f'The check of "{report.publisher}" in publishers.json was due {check_due}.')

    # The source page.
    result = fetch(report.source_url)
    report.http_status = result.status
    if result.status is None:
        add("attention", "UNREACHABLE", f"Could not load the source: {result.error}")
        return report
    if result.status in (404, 410):
        add("attention", "GONE", f"The source page no longer exists (HTTP {result.status}). Find a replacement source.")
        return report
    if result.status in (401, 403, 429):
        add("attention", "BLOCKED", f"The site refused the automatic check (HTTP {result.status}). Open the page in a browser and check it by hand.")
        return report
    if result.status >= 400:
        add("attention", "UNREACHABLE", f"The source returned HTTP {result.status}.")
        return report
    if result.final_url.rstrip("/") != report.source_url.rstrip("/"):
        add("attention", "MOVED", f"The source now redirects to {result.final_url}. Check it and update source_url.")

    is_pdf = "pdf" in result.content_type.lower() or result.body[:5] == b"%PDF-"
    page = extract_pdf_facts(result.body) if is_pdf else extract_html_facts(
        result.body.decode("utf-8", "replace")
    )
    report.page = page
    if page.reviewer:
        add("info", "REVIEWER", f"The page names its reviewer: {page.reviewer}.")
    elif page.review_statement:
        add("info", "REVIEW_STATEMENT", f"The page describes its review: {page.review_statement}")

    # Has the source changed since the version the resource summarizes?
    baseline_text = resource.metadata.get("source_page_date")
    baseline = parse_date(baseline_text) or (
        parse_date(resource.reviewed_at.isoformat()) if resource.reviewed_at else None
    )
    stored_fingerprint = resource.metadata.get("source_sha256")
    page_date = page.change_date

    if page.fingerprint and stored_fingerprint:
        if page.fingerprint != stored_fingerprint:
            add("attention", "SOURCE_CHANGED", "The PDF's contents differ from the version recorded in metadata.source_sha256. Re-check the summary.")
    elif page.fingerprint:
        add("info", "FINGERPRINT", f'To detect future PDF changes, record "source_sha256": "{page.fingerprint}" in metadata when approving.')

    if page_date is None:
        if not (page.fingerprint and stored_fingerprint):
            add("attention", "NO_SOURCE_DATE", "The page does not state when it was updated or reviewed. Check it by hand.")
    elif baseline is None:
        add("attention", "NO_BASELINE", f"The page is dated {page_date}, but the resource does not record which version it summarizes (metadata.source_page_date).")
    elif page_date.is_after(baseline):
        add("attention", "SOURCE_UPDATED", f"The source was updated or reviewed on {page_date}, after the version summarized ({baseline}). Re-check the summary.")
    else:
        add("info", "SOURCE_UNCHANGED", f"The source's date ({page_date}) matches the version summarized ({baseline}).")

    modified = parse_date(page.modified)
    stated = page.stated_date
    if modified and stated and modified.is_after(stated) and (baseline is None or modified.is_after(baseline)):
        add(
            "info",
            "PAGE_RESAVED",
            f"The page's code says it was modified on {modified}, but the date it shows readers is still {stated}. "
            "This is usually a website re-save; open the page if you want to be sure nothing changed.",
        )
    return report


def check_directory(
    resource_directory: Path,
    *,
    publishers_path: Path | None,
    fetch: Fetcher,
    today: date | None = None,
    delay_seconds: float = 0.0,
) -> list[ResourceReport]:
    today = today or datetime.now(timezone.utc).date()
    publishers = load_publishers(publishers_path)
    reports: list[ResourceReport] = []
    for index, path in enumerate(resource_files(resource_directory)):
        if index and delay_seconds:
            time.sleep(delay_seconds)  # be polite; some sites rate-limit (HTTP 429)
        raw = json.loads(path.read_text(encoding="utf-8"))
        resource = KnowledgeResourceInput.model_validate(raw)
        reports.append(
            check_resource(
                resource,
                file=str(path),
                fetch=fetch,
                publishers=publishers,
                today=today,
            )
        )
    return reports


# ---------------------------------------------------------------- output


def format_report(reports: list[ResourceReport]) -> str:
    lines: list[str] = []
    for r in reports:
        mark = "NEEDS ATTENTION" if r.needs_attention else "ok"
        lines.append(f"\n[{mark}] {r.file}")
        lines.append(f"  status: {r.status}   source: {r.source_url}   HTTP {r.http_status}")
        if r.publisher:
            lines.append(f"  publisher: {r.publisher}")
        if r.page:
            p = r.page
            lines.append(
                f"  page: updated {p.updated or '-'} ({p.updated_from or 'not stated'}); "
                f"reviewed {p.reviewed or '-'} ({p.reviewed_from or 'not stated'})"
                + (f"; modified {p.modified} ({p.modified_from})" if p.modified else "")
            )
        for f in r.findings:
            lines.append(f"  {'!' if f.level == 'attention' else '-'} {f.code}: {f.message}")
    attention = sum(r.needs_attention for r in reports)
    lines.append(f"\n{len(reports)} resources checked, {attention} need attention. Nothing was changed.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("resources", nargs="?", default="resources", type=Path)
    parser.add_argument("--publishers", type=Path, default=None, help=f"default: <resources>/{PUBLISHERS_FILE_NAME}")
    parser.add_argument("--json", type=Path, default=None, help="also write the report as JSON to this file")
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between requests (default 1)")
    args = parser.parse_args(argv)

    reports = check_directory(
        args.resources,
        publishers_path=args.publishers or args.resources / PUBLISHERS_FILE_NAME,
        fetch=http_fetcher(),
        delay_seconds=args.delay,
    )
    print(format_report(reports))
    if args.json:
        payload = [
            {**asdict(r), "needs_attention": r.needs_attention} for r in reports
        ]
        args.json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return 1 if any(r.needs_attention for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
