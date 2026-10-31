import hashlib
import json
from datetime import date

from backend.knowledge.ingestion import resource_files
from backend.knowledge.models import KnowledgeResourceInput
from backend.knowledge.source_check import (
    FetchResult,
    PartialDate,
    check_directory,
    check_resource,
    extract_html_facts,
    extract_pdf_facts,
    parse_date,
)

TODAY = date(2026, 10, 19)

# Trimmed copies of the real markup (2026-10-19).
CDC_HTML = """<html><head>
<meta property="og:updated_time" content="2025-02-12T16:09:26-05:00"/>
<meta property="cdc:first_published" content="May 15, 2024"/>
<meta property="cdc:last_updated" content="May 15, 2024"/>
<meta property="cdc:last_reviewed" content="November 20, 2023"/>
</head><body><h1>About Sleep</h1></body></html>"""

NIDDK_HTML = """<html><head>
<meta itemprop="lastReviewed" content="2016-09-26T08:00:00.0000000Z-05:00" />
</head><body><p>Content produced by NIDDK is carefully reviewed by NIDDK scientists
and other experts.</p><p>Last Reviewed September 2016</p></body></html>"""

NHLBI_HTML = """<div class="field--name-field-last-updated">Last updated on
<time datetime="2022-03-24T12:00:00Z" class="datetime"><span>March 24, 2022</span></time></div>"""

NASEM_HTML = """<p>By <span>Christine Stencel</span></p>
<p class="f-ui-02 text-secondary"> Last update February 11, 2004 </p>"""

ARTICLE_HTML = """<script type="application/ld+json">
{"@graph": [{"@type": "MedicalWebPage", "dateModified": "2026-07-01T00:00:00+00:00",
  "lastReviewed": "2026-06-15", "reviewedBy": {"@type": "Person", "name": "Dr. Jane Doe, MD"}}]}
</script>"""

PUBLISHERS = [
    {"name": "CDC", "domains": ["cdc.gov"], "checked_at": "2026-10-01", "check_due_at": "2027-10-01"},
    {"name": "NIDDK", "domains": ["niddk.nih.gov"], "checked_at": None},
]


def make_resource(**overrides) -> KnowledgeResourceInput:
    raw = {
        "external_id": "cdc-sleep",
        "title": "About Sleep",
        "publisher": "CDC",
        "source_url": "https://www.cdc.gov/sleep/about/index.html",
        "topic": "sleep",
        "locale": "en-US",
        "status": "approved",
        "version": 1,
        "reviewed_at": "2026-10-01T00:00:00Z",
        "review_due_at": "2027-10-01T00:00:00Z",
        "reviewed_by": "Reviewer",
        "metadata": {"source_page_date": "2024-05-15"},
        "sections": [{"heading": "h", "content": "c"}],
    }
    raw.update(overrides)
    return KnowledgeResourceInput.model_validate(raw)


def fetcher(status=200, body=CDC_HTML, content_type="text/html", final_url=None, error=None):
    def fetch(url: str) -> FetchResult:
        payload = body.encode() if isinstance(body, str) else body
        return FetchResult(status, final_url or url, content_type, payload, error)

    return fetch


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


def check(resource, fetch):
    return check_resource(resource, file="x.json", fetch=fetch, publishers=PUBLISHERS, today=TODAY)


def test_parse_date_formats_and_precision():
    assert parse_date("December 4, 2025") == PartialDate(2025, 12, 4)
    assert parse_date("Dec. 4, 2025") == PartialDate(2025, 12, 4)
    assert parse_date("September 2016") == PartialDate(2016, 9)
    assert parse_date("2025-12-04T10:21:55-05:00") == PartialDate(2025, 12, 4)
    assert parse_date("2026-01") == PartialDate(2026, 1)
    assert parse_date("20260106215131") == PartialDate(2026, 1, 6)
    assert parse_date("03/02/2026") == PartialDate(2026, 3, 2)  # U.S. month/day/year
    assert parse_date("not a date") is None


def test_reads_last_modified_text_as_on_acl_gov():
    eldercare = extract_html_facts("<p>Last Modified: 03/02/2026</p>")
    assert eldercare.change_date == PartialDate(2026, 3, 2)
    acl_help = extract_html_facts("<p>Last modified on 07/22/2026</p>")
    assert acl_help.change_date == PartialDate(2026, 7, 22)


def test_reads_fda_content_current_as_of():
    fda = extract_html_facts("<dt>Content current as of:</dt>\n<dd><time>10/31/2024</time></dd>")
    assert fda.change_date == PartialDate(2024, 10, 31)
    # Compared at the precision both share: same month is not "after".
    assert not PartialDate(2016, 9, 26).is_after(PartialDate(2016, 9))
    assert PartialDate(2016, 10, 1).is_after(PartialDate(2016, 9))


def test_extracts_content_dates_not_technical_timestamps():
    facts = extract_html_facts(CDC_HTML)
    assert facts.updated == "May 15, 2024"  # not og:updated_time (2025-02-12)
    assert facts.reviewed == "November 20, 2023"
    assert facts.change_date == PartialDate(2024, 5, 15)


def test_extracts_dates_and_review_statement_from_page_text():
    niddk = extract_html_facts(NIDDK_HTML)
    assert niddk.change_date == PartialDate(2016, 9, 26)
    assert "reviewed by NIDDK scientists" in niddk.review_statement
    assert extract_html_facts(NHLBI_HTML).change_date == PartialDate(2022, 3, 24)
    assert extract_html_facts(NASEM_HTML).change_date == PartialDate(2004, 2, 11)


def test_extracts_schema_org_reviewer():
    facts = extract_html_facts(ARTICLE_HTML)
    assert facts.reviewer == "Dr. Jane Doe, MD"
    assert facts.reviewed == "2026-06-15"
    assert facts.modified.startswith("2026-07-01")
    assert facts.change_date == PartialDate(2026, 6, 15)  # the stated review date wins


def test_hidden_modified_date_without_stated_date_is_used():
    html = '<meta property="article:modified_time" content="2026-07-01T16:52:09+00:00"/>'
    assert extract_html_facts(html).change_date == PartialDate(2026, 7, 1)


def test_site_resave_is_a_note_not_a_warning():
    # Real NIDDK markup: hidden dateModified in 2026, visible "Last Reviewed September 2016".
    html = NIDDK_HTML.replace(
        "<body>",
        '<body><script type="application/ld+json">{"@type": "Article", "dateModified": "2026-09-14 19:57:40 -04:00"}</script>',
    )
    resource = make_resource(
        source_url="https://www.niddk.nih.gov/x", metadata={"source_page_date": "2016-09"}
    )
    report = check(resource, fetcher(body=html))
    assert "SOURCE_UPDATED" not in codes(report)
    assert {"SOURCE_UNCHANGED", "PAGE_RESAVED"} <= codes(report)


def test_pdf_uses_latest_moddate_and_fingerprint():
    data = b"%PDF-1.7 /CreationDate (D:20260106185213) /ModDate (D:20260106215131) /ModDate (D:20260106215451)"
    facts = extract_pdf_facts(data)
    assert facts.updated == "20260106215451"
    assert facts.fingerprint == hashlib.sha256(data).hexdigest()


def test_unchanged_source_needs_no_attention():
    report = check(make_resource(), fetcher())
    assert "SOURCE_UNCHANGED" in codes(report)
    assert not report.needs_attention


def test_flags_source_updated_after_the_summarized_version():
    newer = CDC_HTML.replace('cdc:last_updated" content="May 15, 2024', 'cdc:last_updated" content="June 2, 2026')
    report = check(make_resource(), fetcher(body=newer))
    assert "SOURCE_UPDATED" in codes(report)
    assert report.needs_attention


def test_flags_missing_or_blocked_or_moved_sources():
    assert "GONE" in codes(check(make_resource(), fetcher(status=404)))
    assert "BLOCKED" in codes(check(make_resource(), fetcher(status=429)))
    assert "UNREACHABLE" in codes(check(make_resource(), fetcher(status=None, error="DNS failed")))
    moved = check(make_resource(), fetcher(final_url="https://www.cdc.gov/sleep/new.html"))
    assert "MOVED" in codes(moved)


def test_flags_changed_pdf_by_fingerprint():
    data = b"%PDF-1.7 no dates here"
    resource = make_resource(metadata={"source_sha256": "0" * 64})
    report = check(resource, fetcher(body=data, content_type="application/pdf"))
    assert "SOURCE_CHANGED" in codes(report)
    same = make_resource(metadata={"source_sha256": hashlib.sha256(data).hexdigest()})
    report = check(same, fetcher(body=data, content_type="application/pdf"))
    assert {"SOURCE_CHANGED", "NO_SOURCE_DATE"}.isdisjoint(codes(report))


def test_flags_review_and_publisher_problems():
    overdue = check(make_resource(review_due_at="2026-01-01T00:00:00Z"), fetcher())
    assert "REVIEW_OVERDUE" in codes(overdue)
    incomplete = check(make_resource(reviewed_by=None), fetcher())
    assert "REVIEW_INCOMPLETE" in codes(incomplete)
    unlisted = check(make_resource(source_url="https://www.example.org/sleep"), fetcher())
    assert "PUBLISHER_NOT_LISTED" in codes(unlisted)
    unchecked = check(
        make_resource(source_url="https://www.niddk.nih.gov/x", metadata={"source_page_date": "2016-09"}),
        fetcher(body=NIDDK_HTML),
    )
    assert "PUBLISHER_UNCHECKED" in codes(unchecked)


def test_unapproved_resources_are_reported_not_approved(tmp_path):
    resource = make_resource(status="under_review").model_dump(mode="json")
    path = tmp_path / "sleep" / "cdc.json"
    path.parent.mkdir()
    path.write_text(json.dumps(resource), encoding="utf-8")
    group_path = tmp_path / "groups" / "aarp.json"
    group_path.parent.mkdir()
    group_path.write_text(json.dumps({"external_id": "group-1"}), encoding="utf-8")
    publishers = tmp_path / "publishers.json"
    publishers.write_text(json.dumps({"publishers": PUBLISHERS}), encoding="utf-8")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    reports = check_directory(tmp_path, publishers_path=publishers, fetch=fetcher(), today=TODAY)

    assert [r.status for r in reports] == ["under_review"]
    assert "NOT_APPROVED" in codes(reports[0])
    # Read-only: no file was changed, and publishers.json is not treated as a resource.
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert resource_files(tmp_path) == [path]
    assert resource_files(group_path.parent) == []
