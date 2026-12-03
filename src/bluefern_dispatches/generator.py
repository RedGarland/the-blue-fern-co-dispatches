from __future__ import annotations

import argparse
import html
import hashlib
import json
import os
import re
import subprocess
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Any

from bluefern_dispatches.cascadia_weekly import format_coverage_label
from bluefern_dispatches.care_line_render import (
    render_care_line_claim_ledger_html,
    render_care_line_edition_body,
    render_care_line_source_table_html,
)
from bluefern_dispatches.root_homepage import (
    ACTIVE_PRODUCTS,
    annotate_shared_public_state,
    discover_public_releases,
    render_about_from_public_inventory,
    render_dispatch_directory_from_releases,
    render_sitewide_homepage_from_template,
    select_current_desk_by_slug,
    select_effective_latest,
)
from bluefern_dispatches.care_line_release_render import (
    build_public_rows as build_care_line_approved_public_rows,
    load_approved_release as load_care_line_approved_release,
)
from bluefern_dispatches.care_line_sources import (
    DISPATCH_NAME as CARE_LINE_DISPATCH_NAME,
    DISPATCH_SLUG as CARE_LINE_DISPATCH_SLUG,
    DISPATCH_TAGLINE as CARE_LINE_DISPATCH_TAGLINE,
    no_current_update_summary as care_line_no_current_update_summary,
    build_public_edition_report as care_line_public_edition_report,
    load_manual_source_records as load_care_line_manual_sources,
    load_pressure_source_registry as load_care_line_pressure_registry,
    public_archive_title_for_records as care_line_public_archive_title_for_records,
    summary_for_records as care_line_summary_for_records,
    record_is_public as care_line_record_is_public,
    care_line_review_diagnostics as care_line_review_diagnostics,
    validate_manual_source_records as validate_care_line_manual_sources,
    validate_pressure_source_registry as validate_care_line_pressure_registry,
)
from bluefern_dispatches.gaza_sources import filter_recent_duplicate_sources
from bluefern_dispatches.gaza_layout import _add_record_attributes, apply_gaza_archive_layout, apply_gaza_home_layout
from bluefern_dispatches.public_site_visuals import validate_public_site_visuals
from bluefern_dispatches.public_prose import html_contains_public_prose_violations
from bluefern_dispatches.source_based_retrospective_archive import (
    discover_deployed_retrospective_archive_entries,
    render_retrospective_recoveries_section,
)


BASE_URL = "https://dispatches.thebluefernco.com"
BLUE_FERN_URL = "https://thebluefernco.com"
TEMPLATE_VERSION = "dispatches-static-v1"
DEFAULT_BACKUP_ROOT = Path(os.getenv("PUBLISH_BACKUP_ROOT", "output/tmp-backups-pages"))
PUBLIC_ROOT_NAMES = {"site"}
DETAIL_ROOT_NAMES = {"detail", "paid"}
CNAME_VALUE = "dispatches.thebluefernco.com"
PUBLISH_COMMIT_MESSAGE = "Publish Blue Fern dispatches site"
DEFAULT_PAGES_BRANCH = "gh-pages"
PUBLISH_ARTIFACT_FAMILIES = ("no-update",)
ROOT_MASTHEAD_ASSET = "dispatches-from-blue-fern-co.png"
CASCADIA_LOGO_ASSET = "cascadia-logo-placeholder.png"
FAVICON_ASSETS = ["favicon.ico", "favicon-32x32.png", "favicon-16x16.png", "apple-touch-icon.png"]
PUBLIC_SITE_ASSETS = ["site.css", "gaza-logo.png", "bluefern.png", CASCADIA_LOGO_ASSET, ROOT_MASTHEAD_ASSET, *FAVICON_ASSETS]
ROOT_DESCRIPTION = "Source-based dispatches from The Blue Fern Co., organized for public reading, research, and accountability."
CASCADIA_PUBLIC_DESCRIPTION = "The Cascadia Briefing is a weekly, source-backed regional briefing for Washington, Oregon, and Idaho, tracking public systems, infrastructure, health, safety, environment, economy, and resilience."
CASCADIA_RSS_DESCRIPTION = "Weekly source-backed regional briefings for Washington, Oregon, and Idaho."
AMERICAN_PRESSURE_PUBLIC_DESCRIPTION = "Source-based reporting on the pressures reshaping household life across the United States."
CARE_LINE_PUBLIC_DESCRIPTION = (
    "The Care Line Dispatch monitors source-backed reports of healthcare access pressure across the United States - "
    "hospital and clinic strain, rural access loss, coverage disruption, medical affordability, pharmacy access, "
    "staffing pressure, and public-health capacity cuts. It is designed for public reading, research, and accountability."
)
CARE_LINE_RSS_DESCRIPTION = "Source-backed signals of where American healthcare access is under strain."
AMERICAN_PRESSURE_NO_SIGNAL = "No source-backed signal in this edition."
AMERICAN_PRESSURE_REQUIRED_SOURCE_FIELDS = {
    "source_record_id",
    "title",
    "url",
    "publisher",
    "published_at",
    "retrieved_at",
    "summary_or_snippet",
    "source_type",
    "region_scope",
    "category_hint",
    "reliability_tier",
}
CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE_IDENTIFIED = "Reviewed week | No qualifying source-backed regional signals identified"
CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE_SURFACED = "Reviewed week | No qualifying source-backed regional signals surfaced"
CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE = CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE_SURFACED
GAZA_HOME_RECENT_EDITION_LIMIT = 10
GAZA_HOME_RECENT_EDITION_MIN = 3
GAZA_HOME_RECENT_CHECK_LIMIT = 3
GAZA_NO_UPDATE_MESSAGE = "No new source-backed Gaza update met publication threshold today."
GAZA_NO_UPDATE_CLASSIFICATION = "no_publication_needed"
GAZA_PUBLIC_HISTORY_DATE_RE = re.compile(r"(?:/gaza/)?editions/(\d{4}-\d{2}-\d{2})/")
GAZA_HISTORICAL_CATCHUP_ID_RE = re.compile(r"gaza-historical-catchup-[a-z0-9][a-z0-9-]{2,80}")
GAZA_PUBLIC_HISTORY_CATCHUP_RE = re.compile(
    r"(?:(?:https://dispatches\.thebluefernco\.com)?/gaza/)?catchups/(gaza-historical-catchup-[a-z0-9][a-z0-9-]{2,80})/"
)
GAZA_NO_UPDATE_STATUS_RE = re.compile(r"gaza/status/no-updates/(\d{4}-\d{2}-\d{2})\.json$")
GAZA_HISTORICAL_CATCHUP_REQUIRED_FILES = (
    "index.html",
    "edition_manifest.json",
    "sources_manifest.json",
    "curation_manifest.json",
    "dedupe_report.json",
)
GAZA_AUDIO_INDEX_DATE_RE = re.compile(r'<span class="gaza-audio-index-date"><strong>(\d{4}-\d{2}-\d{2})</strong>')
GAZA_AUDIO_PODCAST_DATE_RE = re.compile(r"/gaza/audio/(\d{4}-\d{2}-\d{2})-transcript\.html")
GAZA_HOME_EDITION_LIST_RE = re.compile(
    r'<ul class="(?P<class>[^"]*\bedition-list\b[^"]*)">(?P<body>.*?)</ul>',
    re.DOTALL,
)
EXPECT_DISPATCH_CHOICES = ("gaza", "cascadia", "american-pressure", "food-line", "care-line", "all")
ALL_EXPECT_DISPATCHES = ("gaza", "cascadia", "american-pressure", "food-line", "care-line")
DISPATCH_CATALOG: dict[str, dict[str, Any]] = {
    "gaza": {"label": "Gaza", "public_visible": True},
    "cascadia": {"label": "Cascadia", "public_visible": True},
    "american-pressure": {"label": "American Pressure", "public_visible": True},
    "food-line": {"label": "Food Line Dispatch", "public_visible": True},
    "care-line": {"label": "The Care Line Dispatch", "public_visible": True},
}
DISPATCH_LABELS = {slug: str(meta.get("label") or slug) for slug, meta in DISPATCH_CATALOG.items()}
ONLY_DISPATCH_CHOICES = ("gaza", "cascadia", "american-pressure", "food-line", "care-line")


def dispatch_public_visible(slug: str) -> bool:
    meta = DISPATCH_CATALOG.get(slug, {})
    return bool(meta.get("public_visible", True))


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    title: str
    url: str
    publisher: str
    published_at: str | None
    retrieved_at: str
    archive_path: str | None
    used_in_story_ids: list[str]
    claim_ids: list[str]
    dispatch_slug: str
    edition_date: str


@dataclass(frozen=True)
class StoryRecord:
    story_id: str
    title: str
    summary: str
    category: str
    score: int
    scoring_reasons: list[str]
    included_in_public_summary: bool
    included_in_detail_dataset: bool
    source_ids: list[str]
    excluded_reason: str | None = None
    editorial_admin_copy: bool = False


@dataclass(frozen=True)
class DispatchConfig:
    slug: str
    name: str
    edition_date: str
    tagline: str
    logo: str
    sources: list[SourceRecord]
    stories: list[StoryRecord]
    body_html: str | None = None
    detail_artifacts: list[str] | None = None
    raw_records: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class GazaHistoricalCatchupEntry:
    catchup_id: str
    publication_date: str
    published_at: str
    public_path: str
    public_url: str
    title: str
    description: str


@dataclass(frozen=True)
class GazaNoUpdateEntry:
    date: str
    message: str
    source_count: int | None
    classification: str
    run_manifest_path: str
    collection_report_path: str


@dataclass(frozen=True)
class BriefingPresentation:
    date: str
    href: str
    title: str
    summary: str
    source_count: int | None
    story_count: int | None
    type_label: str
    is_no_update: bool = False


GAZA_BODY_HTML = """<p><strong>Dispatches From Gaza</strong></p>
<p>Daily Briefing - 2026-05-03</p>
<p>Today's Gaza briefing: Israel has issued threats to resume war in
Gaza to compel the disarmament of militant groups, signaling a breakdown
in a fragile truce.</p>
<h2 id="at-a-glance">At a Glance</h2>
<ul>
<li>How Israel Is Using the Same Tactics in Lebanon That It Did in Gaza
- The New York Times</li>
<li>U.S. to close Israel command center overseeing Gaza truce as Trump
plan stalls - Haaretz</li>
<li>Court extends detention of 2 Gaza flotilla activists accused of
Hamas links - The Times of Israel</li>
</ul>
<h2 id="top-story">Top Story</h2>
<h3 id="how-israel-is-using-the-same-tactics-in-lebanon-that-it-did-in-gaza---the-new-york-times">How
Israel Is Using the Same Tactics in Lebanon That It Did in Gaza - The
New York Times</h3>
<p>Today, Israel has issued threats to resume war in Gaza to compel the
disarmament of militant groups, signaling a breakdown in a fragile
truce. Meanwhile, the court extended the detention of two Gaza flotilla
activists accused of links to Hamas, adding to tensions. Also notable is
reporting that Israel's military tactics in Lebanon echo those
previously used in Gaza. What remains unclear is the immediate
likelihood of renewed large-scale fighting, despite Israel's warnings
and ongoing political moves within Gaza, including Hamas preparing to
elect a new leader. It's also uncertain how the international community,
including US decisions like closing their Gaza mission and command
center, will influence the dynamics on the ground. Looking ahead,
attention turns to the Israeli security cabinet's upcoming discussions
on Gaza and Hamas's political developments. These factors will shape
whether tensions escalate or if diplomatic efforts can stabilize the
situation.</p>
<p><em>Source: <a href="https://news.google.com/rss/articles/CBMirwFBVV95cUxNZlljbzhabF9fQVBUakFVMl9yQ2RfSWdEM3l5bzJpZThveWtVX3lfaWhHQkRqaklxSWtBZE5CYlZSdC16SDhUbW5NTWs2bFo5aW45dlB2UDEwU2dOc1VBWmlRcmVfbzlvbjdUZG9BejJSeTZFdW9qUUd3WDdkMm1mNkpVUmpSZXFDQnllUHZ1SzBFbUpyNlBXRHdwMVZMeXVDcWV6UG1hT1Z2QmdzWkRF" target="_blank" rel="noopener noreferrer">News</a></em></p>
<h2 id="other-developments">Other Developments</h2>
<h3 id="u.s.-to-close-israel-command-center-overseeing-gaza-truce-as-trump-plan-stalls---haaretz">U.S.
to close Israel command center overseeing Gaza truce as Trump plan
stalls - Haaretz</h3>
<p><em>Source: <a href="https://news.google.com/rss/articles/CBMi8wFBVV95cUxOM2t6STREVWZmdHkydFBaX21aLUw3RDdSRHBKcWdrTmw5WHV6RFlOcjhJMmxTOWxKbDNlclEwelE1U2toVGFtNjMzSnBmVXAzc05hVF85eHl3OHZiZUxoMWtXc01LR3NaNUJ5cEh4NF9UMENTNVJrd2F2bm4zLWY4U2taekRkVXdtRWFNZV9zalFkMkV2bHF6MGgwYlU4RTM0UEpOTEZONFNiaHo3cVFyT0pwcFFocGl6S01seG1Fb08zY3N4aTFFUGtZZXVzR2FIX0lEbmlqUG1XXzBjVVNvRGtZSmdwSjlUdzNDbFJmMm1mSUE" target="_blank" rel="noopener noreferrer">News</a></em></p>
<h3 id="court-extends-detention-of-2-gaza-flotilla-activists-accused-of-hamas-links---the-times-of-israel">Court
extends detention of 2 Gaza flotilla activists accused of Hamas links -
The Times of Israel</h3>
<p><em>Source: <a href="https://news.google.com/rss/articles/CBMiqgFBVV95cUxNeE1nbHF0MXR5cUNKMTBrcmhINFc3Q3lEV053ZTVDVXVVaW9KVndOT0YwWC15UlZnYTBRd0ZTTXI2Slc1bEtEYmpVOTFiZ0JQR3B3U0JSdkJUV2NKZU9iNUU1WTlTMzhyRENiN1J1NkVDcEQ0Q0ZHRnhBRjF3SUF5b2VhcGotWWswcTlzaHlsSFBtZ3BvZERyZFMtUmwtWTBseWRJd1prV2tLd9IBrwFBVV95cUxNZm5UX0N1NFc3TnZsN3J1d0ZHLUFaYmp0RDhLZFYzb2NoZ245dHJINUZ2WFVUT1BvLWV6VzUyTGV2SUhCVHl4cFR2Vk1KQUl4dmZ3MkM0WDdadXh6Z0FwV0tYTE9DOUFQMXk3c2JPMU94cEU4aWhScHlyWDFMLUlaM1c1Z3NHeHpoaWRLb0ZDdXdpRHJFcllhaUdxNkdkblpGWngxdkFhUmZpT184V2pR" target="_blank" rel="noopener noreferrer">News</a></em></p>
<h2 id="source-note">Source Note</h2>
<p>This dispatch is compiled from publicly available reporting and
should be read as a neutral informational summary. Source links are
included where available.</p>"""


def gaza_body_html(edition_date: str) -> str:
    return GAZA_BODY_HTML.replace("Daily Briefing - 2026-05-03", f"Daily Briefing - {edition_date}")


def _american_pressure_fixtures(root: Path, edition_date: str) -> tuple[Any, Path | None]:
    base = root / "data" / "dispatches" / "american-pressure" / "sources"
    direct = base / edition_date / "manual_sources.json"
    if direct.exists():
        return json.loads(direct.read_text(encoding="utf-8")), direct
    if not base.exists():
        return [], None
    dated = sorted(path for path in base.glob("*/manual_sources.json") if path.is_file())
    if not dated:
        return [], None
    chosen = dated[-1]
    return json.loads(chosen.read_text(encoding="utf-8")), chosen


def _normalize_american_pressure_fixture_rows(
    raw_payload: Any,
    fixture_path: Path | None,
    warnings: list[str],
    errors: list[str],
) -> list[dict[str, Any]]:
    if fixture_path is None:
        return []
    path_label = str(fixture_path)
    expected = "expected JSON root to be a list of records or an object with a 'sources' list"
    if isinstance(raw_payload, list):
        rows = raw_payload
    elif isinstance(raw_payload, dict):
        rows = raw_payload.get("sources")
        if not isinstance(rows, list):
            errors.append(f"american-pressure manual sources file has invalid shape: {path_label}; {expected}")
            return []
    else:
        errors.append(f"american-pressure manual sources file has invalid shape: {path_label}; {expected}")
        return []
    valid_rows: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            warnings.append(
                f"american-pressure fixture record {index + 1} in {path_label} is not an object; got {type(row).__name__}"
            )
            continue
        valid_rows.append(row)
    return valid_rows


def _care_line_fixtures(root: Path, edition_date: str) -> tuple[Any, Path | None]:
    base = root / "data" / "dispatches" / "care-line" / "sources"
    direct = base / edition_date / "manual_sources.json"
    discovered = base / edition_date / "discovered_sources.json"
    if direct.exists() or discovered.exists():
        rows: list[Any] = []
        if direct.exists():
            rows.extend(json.loads(direct.read_text(encoding="utf-8")))
        if discovered.exists():
            rows.extend(json.loads(discovered.read_text(encoding="utf-8")))
        return rows, direct if direct.exists() else discovered
    return [], None


def _latest_care_line_fixture_date(root: Path) -> str | None:
    base = root / "data" / "dispatches" / "care-line" / "sources"
    if not base.exists():
        return None
    dated = sorted(
        {
            path.parent.name
            for path in list(base.glob("*/manual_sources.json")) + list(base.glob("*/discovered_sources.json"))
            if path.is_file()
        }
    )
    return dated[-1] if dated else None


def _normalize_care_line_fixture_rows(
    raw_payload: Any,
    fixture_path: Path | None,
    warnings: list[str],
    errors: list[str],
) -> list[dict[str, Any]]:
    if fixture_path is None:
        return []
    path_label = str(fixture_path)
    expected = "expected JSON root to be a list of records or an object with a 'sources' list"
    if isinstance(raw_payload, list):
        rows = raw_payload
    elif isinstance(raw_payload, dict):
        rows = raw_payload.get("sources")
        if not isinstance(rows, list):
            errors.append(f"care-line manual sources file has invalid shape: {path_label}; {expected}")
            return []
    else:
        errors.append(f"care-line manual sources file has invalid shape: {path_label}; {expected}")
        return []
    valid_rows: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            warnings.append(f"care-line fixture record {index + 1} in {path_label} is not an object; got {type(row).__name__}")
            continue
        valid_rows.append(row)
    return valid_rows


def _build_care_line_dispatch(
    root: Path,
    now: str,
    edition_date: str,
    warnings: list[str],
    errors: list[str],
    *,
    publication_scope: dict[str, Any] | None = None,
) -> DispatchConfig:
    data_root = root / "data" / "dispatches" / "care-line"
    registry_file = data_root / "pressure_source_registry.json"
    direct_fixture = data_root / "sources" / edition_date / "manual_sources.json"
    any_fixture = data_root / "sources"
    approved_release = load_care_line_approved_release(root, edition_date)
    if approved_release is not None:
        rows = build_care_line_approved_public_rows(approved_release)
        if not registry_file.exists() and not direct_fixture.exists() and not any_fixture.exists():
            warnings.append("care-line data tree is not present; using approved release snapshot")
        try:
            registry = load_care_line_pressure_registry(root)
        except FileNotFoundError as exc:
            warnings.append(str(exc))
            registry = []
        except Exception as exc:
            warnings.append(f"care-line registry validation failed: {exc}")
            registry = []
        else:
            errors.extend(validate_care_line_pressure_registry(registry))
        public_rows = [row for row in rows if care_line_record_is_public(row)]
        body_html = render_care_line_edition_body(public_rows, edition_date)
        if not registry:
            warnings.append("care-line pressure source registry is empty")
        return DispatchConfig(
            slug=CARE_LINE_DISPATCH_SLUG,
            name=CARE_LINE_DISPATCH_NAME,
            edition_date=edition_date,
            tagline=CARE_LINE_DISPATCH_TAGLINE,
            logo="care-line-logo.png",
            sources=[
                SourceRecord(
                    source_id=str(row.get("source_record_id") or ""),
                    title=str(row.get("title") or ""),
                    url=str(row.get("url") or ""),
                    publisher=str(row.get("publisher") or ""),
                    published_at=str(row.get("published_at") or None) if row.get("published_at") is not None else None,
                    retrieved_at=str(row.get("retrieved_at") or now),
                    archive_path=None,
                    used_in_story_ids=[f"care-line-story-{index:03d}"],
                    claim_ids=[f"care-line-claim-{index:03d}"],
                    dispatch_slug=CARE_LINE_DISPATCH_SLUG,
                    edition_date=edition_date,
                )
                for index, row in enumerate(public_rows, start=1)
            ],
            stories=[
                StoryRecord(
                    story_id=f"care-line-story-{index:03d}",
                    title=str(row.get("title") or ""),
                    summary=str(row.get("claim_supported") or row.get("pressure_summary") or row.get("summary_or_snippet") or ""),
                    category=str(row.get("public_inclusion_bucket") or "Other Care Line Signals"),
                    score=100 if row.get("included_as_lead") is True else 90,
                    scoring_reasons=[str(row.get("pressure_reason") or "source-backed approved release record")],
                    included_in_public_summary=True,
                    included_in_detail_dataset=False,
                    source_ids=[str(row.get("source_record_id") or "")],
                )
                for index, row in enumerate(public_rows, start=1)
            ],
            body_html=body_html,
            detail_artifacts=[],
            raw_records=rows,
        )
    if not registry_file.exists() and not direct_fixture.exists() and not any_fixture.exists():
        warnings.append("care-line data tree is not present; skipping care-line dispatch build")
        return DispatchConfig(
            slug=CARE_LINE_DISPATCH_SLUG,
            name=CARE_LINE_DISPATCH_NAME,
            edition_date=edition_date,
            tagline=CARE_LINE_DISPATCH_TAGLINE,
            logo="care-line-logo.png",
            sources=[],
            stories=[],
            body_html=render_care_line_edition_body([], edition_date),
            detail_artifacts=[],
            raw_records=[],
        )
    try:
        registry = load_care_line_pressure_registry(root)
        errors.extend(validate_care_line_pressure_registry(registry))
    except FileNotFoundError as exc:
        errors.append(str(exc))
        registry = []
    except Exception as exc:
        errors.append(f"care-line registry validation failed: {exc}")
        registry = []
    raw_payload, fixture_path = _care_line_fixtures(root, edition_date)
    rows = _normalize_care_line_fixture_rows(raw_payload, fixture_path, warnings, errors)
    # A guarded Signal Wire publication is selected from reviewed records and
    # Universal Events.  The legacy discovery fixture is retained for
    # traceability/artifact rendering, but its older schema must not become a
    # blocking validator for an explicitly selected Signal Wire slice.
    scoped_signal_wire = bool(publication_scope and publication_scope.get("selected_dispatches") == [CARE_LINE_DISPATCH_SLUG])
    if not scoped_signal_wire:
        errors.extend(validate_care_line_manual_sources(rows))
    if not rows:
        warnings.append("care-line has no fixture records; rendering a no-current-update edition")
    if fixture_path is None:
        warnings.append("care-line fixture file missing under data/dispatches/care-line/sources")

    sources: list[SourceRecord] = []
    stories: list[StoryRecord] = []
    for index, row in enumerate(rows, start=1):
        source_id = str(row.get("source_record_id") or f"care-line-src-{index:03d}")
        story_id = f"care-line-story-{index:03d}"
        included = row.get("qualifies_for_public_inclusion") is True and row.get("pressure_signal") is True
        if included:
            sources.append(
                SourceRecord(
                    source_id=source_id,
                    title=str(row.get("title") or ""),
                    url=str(row.get("url") or ""),
                    publisher=str(row.get("publisher") or ""),
                    published_at=str(row.get("published_at") or None) if row.get("published_at") is not None else None,
                    retrieved_at=str(row.get("retrieved_at") or now),
                    archive_path=None,
                    used_in_story_ids=[story_id],
                    claim_ids=[f"care-line-claim-{index:03d}"],
                    dispatch_slug=CARE_LINE_DISPATCH_SLUG,
                    edition_date=edition_date,
                )
            )
            stories.append(
                StoryRecord(
                    story_id=story_id,
                    title=str(row.get("title") or ""),
                    summary=str(row.get("claim_supported") or row.get("pressure_summary") or row.get("summary_or_snippet") or ""),
                    category=str(row.get("public_inclusion_bucket") or "Other Care Line Signals"),
                    score=100 if row.get("included_as_lead") is True else 90,
                    scoring_reasons=[str(row.get("pressure_reason") or "source-backed pilot record")],
                    included_in_public_summary=True,
                    included_in_detail_dataset=False,
                    source_ids=[source_id],
                )
            )
        else:
            sources.append(
                SourceRecord(
                    source_id=source_id,
                    title=str(row.get("title") or ""),
                    url=str(row.get("url") or ""),
                    publisher=str(row.get("publisher") or ""),
                    published_at=str(row.get("published_at") or None) if row.get("published_at") is not None else None,
                    retrieved_at=str(row.get("retrieved_at") or now),
                    archive_path=None,
                    used_in_story_ids=[],
                    claim_ids=[],
                    dispatch_slug=CARE_LINE_DISPATCH_SLUG,
                    edition_date=edition_date,
                )
            )

    if not sources:
        warnings.append("care-line has no source-backed fixture records; rendering a no-current-update page")
    if not registry:
        warnings.append("care-line pressure source registry is empty")

    public_rows = [row for row in rows if care_line_record_is_public(row)]
    public_summary = care_line_summary_for_records(public_rows) if public_rows else care_line_no_current_update_summary()
    body_html = render_care_line_edition_body(public_rows, edition_date)
    return DispatchConfig(
        slug=CARE_LINE_DISPATCH_SLUG,
        name=CARE_LINE_DISPATCH_NAME,
        edition_date=edition_date,
        tagline=CARE_LINE_DISPATCH_TAGLINE,
        logo="care-line-logo.png",
        sources=sources,
        stories=stories,
        body_html=body_html,
        detail_artifacts=[],
        raw_records=rows,
    )


def _source_category_to_story_category(source_category_hint: str) -> str:
    value = source_category_hint.strip().lower()
    if value in {"food", "food-pressure"}:
        return "food-pressure"
    if value in {"health", "health-access"}:
        return "health-access-pressure"
    if value in {"household", "household-cost"}:
        return "household-cost-pressure"
    if value in {"environment", "environmental"}:
        return "environmental-pressure"
    return "local-systems-note"


def _render_american_pressure_section(title: str, story: StoryRecord | None, source: SourceRecord | None) -> str:
    if not story or not source:
        return f"<h2>{html.escape(title)}</h2><p>{AMERICAN_PRESSURE_NO_SIGNAL}</p>"
    published = source.published_at or "date not listed"
    return (
        f"<h2>{html.escape(title)}</h2>"
        f"<p>{html.escape(story.summary)}</p>"
        f"<p><em>Source: <a href=\"{html.escape(source.url)}\" target=\"_blank\" rel=\"noopener noreferrer\">"
        f"{html.escape(source.title)}</a> ({html.escape(source.publisher)}, {html.escape(published)})</em></p>"
    )


def _render_american_pressure_body(stories: list[StoryRecord], sources: list[SourceRecord]) -> str:
    by_category = {story.category: story for story in stories}
    by_source_id = {source.source_id: source for source in sources}

    top_story = stories[0] if stories else None
    top_source = by_source_id.get(top_story.source_ids[0]) if top_story and top_story.source_ids else None
    if top_story and top_source:
        top_html = (
            "<h2>Top Signal</h2>"
            f"<p>{html.escape(top_story.summary)}</p>"
            f"<p><em>Source: <a href=\"{html.escape(top_source.url)}\" target=\"_blank\" rel=\"noopener noreferrer\">"
            f"{html.escape(top_source.title)}</a> ({html.escape(top_source.publisher)})</em></p>"
        )
    else:
        top_html = f"<h2>Top Signal</h2><p>{AMERICAN_PRESSURE_NO_SIGNAL}</p>"

    sections = [
        ("Food Pressure", "food-pressure"),
        ("Health Access Pressure", "health-access-pressure"),
        ("Household Cost Pressure", "household-cost-pressure"),
        ("Environmental Pressure", "environmental-pressure"),
        ("Local Systems Note", "local-systems-note"),
    ]
    section_html = []
    for section_title, category in sections:
        story = by_category.get(category)
        source = by_source_id.get(story.source_ids[0]) if story and story.source_ids else None
        section_html.append(_render_american_pressure_section(section_title, story, source))

    why_it_matters = (
        "<h2>What Changed / Why It Matters</h2>"
        f"<p>{AMERICAN_PRESSURE_NO_SIGNAL}</p>"
        if len(stories) < 2
        else f"<h2>What Changed / Why It Matters</h2><p>{html.escape(stories[1].summary)}</p>"
    )

    source_lines = []
    for story in stories:
        for source_id in story.source_ids:
            source = by_source_id.get(source_id)
            if not source:
                continue
            source_lines.append(
                f"<li><a href=\"{html.escape(source.url)}\" target=\"_blank\" rel=\"noopener noreferrer\">{html.escape(source.title)}</a> - "
                f"{html.escape(source.publisher)}</li>"
            )
    sources_html = "<h2>Sources</h2><ul>" + "".join(source_lines) + "</ul>" if source_lines else f"<h2>Sources</h2><p>{AMERICAN_PRESSURE_NO_SIGNAL}</p>"
    return f"<p><strong>The American Pressure Dispatch</strong></p>{top_html}{''.join(section_html)}{why_it_matters}{sources_html}"


def _build_american_pressure_dispatch(root: Path, now: str, date: str, warnings: list[str], errors: list[str]) -> DispatchConfig:
    fixture_payload, fixture_path = _american_pressure_fixtures(root, date)
    fixture_rows = _normalize_american_pressure_fixture_rows(fixture_payload, fixture_path, warnings, errors)
    valid_rows: list[dict[str, Any]] = []
    for index, row in enumerate(fixture_rows):
        missing = sorted(AMERICAN_PRESSURE_REQUIRED_SOURCE_FIELDS - set(row.keys()))
        if missing:
            warnings.append(f"american-pressure fixture record {index + 1} missing required fields: {', '.join(missing)}")
            continue
        valid_rows.append(row)
    sources: list[SourceRecord] = []
    stories: list[StoryRecord] = []
    for index, row in enumerate(valid_rows, start=1):
        source_id = str(row["source_record_id"])
        story_id = f"american-pressure-story-{index:03d}"
        category = _source_category_to_story_category(str(row.get("category_hint") or ""))
        sources.append(
            SourceRecord(
                source_id=source_id,
                title=str(row["title"]),
                url=str(row["url"]),
                publisher=str(row["publisher"]),
                published_at=str(row["published_at"]),
                retrieved_at=str(row.get("retrieved_at") or now),
                archive_path=None,
                used_in_story_ids=[story_id],
                claim_ids=[f"american-pressure-claim-{index:03d}"],
                dispatch_slug="american-pressure",
                edition_date=date,
            )
        )
        stories.append(
            StoryRecord(
                story_id=story_id,
                title=str(row["title"]),
                summary=str(row["summary_or_snippet"]),
                category=category,
                score=50,
                scoring_reasons=["source-backed fixture record"],
                included_in_public_summary=True,
                included_in_detail_dataset=False,
                source_ids=[source_id],
            )
        )
    if not sources:
        warnings.append("american-pressure has no source-backed fixture records; rendering no-signal page")
    if fixture_path is None:
        warnings.append("american-pressure fixture file missing under data/dispatches/american-pressure/sources")
    return DispatchConfig(
        slug="american-pressure",
        name="The American Pressure Dispatch",
        edition_date=date,
        tagline="Source-based reporting on household pressure in the United States",
        logo="american-pressure-logo.png",
        sources=sources,
        stories=stories,
        body_html=_render_american_pressure_body(stories, sources),
        detail_artifacts=[],
    )


def seed_dispatches(
    root: Path,
    now: str,
    warnings: list[str],
    errors: list[str],
    dispatch_seed_dates: dict[str, str] | None = None,
    publication_scope: dict[str, Any] | None = None,
) -> list[DispatchConfig]:
    # Use explicit seed edition date if provided via env, otherwise default
    # to the current run date (the 'now' param is an ISO timestamp).
    env_date = os.getenv("BLUEFERN_SEED_EDITION_DATE")
    if env_date and env_date.strip():
        date = env_date.strip()
    else:
        # 'now' is an ISO timestamp from build_site; extract YYYY-MM-DD
        date = (now or "").split("T")[0] or "2026-05-03"
    dispatch_seed_dates = dispatch_seed_dates or {}
    ap_date = dispatch_seed_dates.get("american-pressure", date)
    care_line_date = dispatch_seed_dates.get("care-line") or _latest_care_line_fixture_date(root) or date
    gaza_date = dispatch_seed_dates.get("gaza", date)
    gaza_sources = [
        SourceRecord("gaza-src-001", "How Israel Is Using the Same Tactics in Lebanon That It Did in Gaza", "https://news.google.com/rss/articles/CBMirwFBVV95cUxNZlljbzhabF9fQVBUakFVMl9yQ2RfSWdEM3l5bzJpZThveWtVX3lfaWhHQkRqaklxSWtBZE5CYlZSdC16SDhUbW5NTWs2bFo5aW45dlB2UDEwU2dOc1VBWmlRcmVfbzlvbjdUZG9BejJSeTZFdW9qUUd3WDdkMm1mNkpVUmpSZXFDQnllUHZ1SzBFbUpyNlBXRHdwMVZMeXVDcWV6UG1hT1Z2QmdzWkRF", "The New York Times", None, now, None, ["gaza-story-001"], ["gaza-claim-001"], "gaza", gaza_date),
        SourceRecord("gaza-src-002", "U.S. to close Israel command center overseeing Gaza truce as Trump plan stalls", "https://news.google.com/rss/articles/CBMi8wFBVV95cUxOM2t6STREVWZmdHkydFBaX21aLUw3RDdSRHBKcWdrTmw5WHV6RFlOcjhJMmxTOWxKbDNlclEwelE1U2toVGFtNjMzSnBmVXAzc05hVF85eHl3OHZiZUxoMWtXc01LR3NaNUJ5cEh4NF9UMENTNVJrd2F2bm4zLWY4U2taekRkVXdtRWFNZV9zalFkMkV2bHF6MGgwYlU4RTM0UEpOTEZONFNiaHo3cVFyT0pwcFFocGl6S01seG1Fb08zY3N4aTFFUGtZZXVzR2FIX0lEbmlqUG1XXzBjVVNvRGtZSmdwSjlUdzNDbFJmMm1mSUE", "Haaretz", None, now, None, ["gaza-story-001"], ["gaza-claim-002"], "gaza", gaza_date),
        SourceRecord("gaza-src-003", "Court extends detention of 2 Gaza flotilla activists accused of Hamas links", "https://news.google.com/rss/articles/CBMiqgFBVV95cUxNeE1nbHF0MXR5cUNKMTBrcmhINFc3Q3lEV053ZTVDVXVVaW9KVndOT0YwWC15UlZnYTBRd0ZTTXI2Slc1bEtEYmpVOTFiZ0JQR3B3U0JSdkJUV2NKZU9iNUU1WTlTMzhyRENiN1J1NkVDcEQ0Q0ZHRnhBRjF3SUF5b2VhcGotWWswcTlzaHlsSFBtZ3BvZERyZFMtUmwtWTBseWRJd1prV2tLd9IBrwFBVV95cUxNZm5UX0N1NFc3TnZsN3J1d0ZHLUFaYmp0RDhLZFYzb2NoZ245dHJINUZ2WFVUT1BvLWV6VzUyTGV2SUhCVHl4cFR2Vk1KQUl4dmZ3MkM0WDdadXh6Z0FwV0tYTE9DOUFQMXk3c2JPMU94cEU4aWhScHlyWDFMLUlaM1c1Z3NHeHpoaWRLb0ZDdXdpRHJFcllhaUdxNkdkblpGWngxdkFhUmZpT184V2pR", "The Times of Israel", None, now, None, ["gaza-story-001"], ["gaza-claim-003"], "gaza", gaza_date),
    ]
    cascadia_sources = [
        SourceRecord("cascadia-src-001", "Placeholder source record for Cascadia launch edition", f"{BASE_URL}/cascadia/editions/{date}/sources_manifest.json", "Blue Fern Dispatch Records", f"{date}T00:00:00Z", now, None, ["cascadia-story-001"], ["cascadia-admin-001"], "cascadia", date)
    ]
    return [
        DispatchConfig(
            slug="gaza",
            name="Dispatches From Gaza",
            edition_date=gaza_date,
            tagline="Daily briefing",
            logo="gaza-logo.png",
            sources=gaza_sources,
            stories=[StoryRecord("gaza-story-001", f"Dispatches From Gaza - {gaza_date}", "Structured daily briefing synthesizing key developments from public reporting.", "humanitarian", 100, ["Preserved from existing Gaza public edition."], True, False, [s.source_id for s in gaza_sources])],
            body_html=gaza_body_html(gaza_date),
            detail_artifacts=[],
        ),
        _build_american_pressure_dispatch(root, now, ap_date, warnings, errors),
        _build_care_line_dispatch(
            root,
            now,
            care_line_date,
            warnings,
            errors,
            publication_scope=publication_scope,
        ),
        DispatchConfig(
            slug="cascadia",
            name="The Cascadia Briefing",
            edition_date=date,
            tagline=CASCADIA_RSS_DESCRIPTION,
            logo=CASCADIA_LOGO_ASSET,
            sources=cascadia_sources,
            stories=[StoryRecord("cascadia-story-001", "Launch placeholder", "The Cascadia dispatch area is prepared for dated, source-backed system briefings.", "editorial-admin", 0, ["Administrative launch placeholder; not a factual regional signal."], True, False, ["cascadia-src-001"], editorial_admin_copy=True)],
            detail_artifacts=[],
        ),
    ]


def asdicts(records: list[Any]) -> list[dict[str, Any]]:
    return [record.__dict__ for record in records]


def validate_traceability(dispatches: list[DispatchConfig]) -> list[str]:
    errors: list[str] = []
    for dispatch in dispatches:
        source_ids = {source.source_id for source in dispatch.sources}
        for story in dispatch.stories:
            if story.included_in_public_summary and not story.editorial_admin_copy and not story.source_ids:
                errors.append(f"{dispatch.slug}:{story.story_id} is public but has no source records")
            missing = [source_id for source_id in story.source_ids if source_id not in source_ids]
            if missing:
                errors.append(f"{dispatch.slug}:{story.story_id} references missing source ids: {', '.join(missing)}")
    return errors


def ensure_public_detail_separation(site_root: Path, detail_roots: list[Path]) -> list[str]:
    errors: list[str] = []
    site_root_resolved = site_root.resolve()
    for detail_root in detail_roots:
        resolved = detail_root.resolve()
        if site_root_resolved == resolved or site_root_resolved in resolved.parents:
            errors.append(f"detail path {resolved} is inside public site output {site_root_resolved}")
        if resolved.name in PUBLIC_ROOT_NAMES:
            errors.append(f"detail path {resolved} uses a public root name")
    return errors


def public_site_contains_detail_artifacts(site_root: Path) -> list[str]:
    if not site_root.exists():
        return []
    blocked = []
    for path in site_root.rglob("*"):
        if not path.is_file():
            continue
        relative_parts = path.relative_to(site_root).parts
        if relative_parts and relative_parts[0] in DETAIL_ROOT_NAMES:
            blocked.append(str(path))
    return blocked


def public_site_contains_blocked_public_text(site_root: Path) -> list[str]:
    if not site_root.exists():
        return []
    blocked: list[str] = []
    needles = ("output/detail", "output/paid", "cascadia_signal_records")
    for path in site_root.rglob("*"):
        if ".git" in path.relative_to(site_root).parts:
            continue
        if not path.is_file() or path.suffix.lower() not in {".html", ".json", ".xml", ".css", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(needle in text for needle in needles):
            blocked.append(str(path))
    return blocked


def write_text(path: Path, content: str, dry_run: bool, wrote: list[str]) -> None:
    wrote.append(str(path))
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_bytes(path: Path, content: bytes, dry_run: bool, wrote: list[str]) -> None:
    wrote.append(str(path))
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def copy_asset(src: Path, dst: Path, dry_run: bool, wrote: list[str], warnings: list[str]) -> None:
    if not src.exists():
        warnings.append(f"Missing asset: {src}")
        return
    wrote.append(str(dst))
    if dry_run:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def real_dispatch_edition_files(root: Path, slug: str, edition_date: str) -> list[Path]:
    edition_dir = root / "output" / "dispatches" / slug / "editions" / edition_date
    required_names = ["index.html", "edition_manifest.json", "sources_manifest.json", "curation_manifest.json"]
    if slug == CARE_LINE_DISPATCH_SLUG:
        required_names.extend(["source_table.html", "claim_ledger.html"])
    files = [edition_dir / name for name in required_names]
    if all(path.exists() for path in files):
        return sorted(path for path in edition_dir.iterdir() if path.is_file())
    return []


def copy_real_dispatch_edition(root: Path, slug: str, edition_date: str, site_root: Path, dry_run: bool, wrote: list[str]) -> bool:
    files = real_dispatch_edition_files(root, slug, edition_date)
    if not files:
        return False
    source_dir = root / "output" / "dispatches" / slug / "editions" / edition_date
    target_dir = site_root / slug / "editions" / edition_date
    for source in files:
        target = target_dir / source.relative_to(source_dir)
        wrote.append(str(target))
        if dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.name == "index.html":
            target.write_text(ensure_favicon_links(source.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            shutil.copy2(source, target)
    return True


def existing_public_edition_files(site_root: Path, slug: str, edition_date: str) -> list[Path]:
    edition_dir = site_root / slug / "editions" / edition_date
    required_names = ["index.html", "edition_manifest.json", "sources_manifest.json", "curation_manifest.json"]
    if slug == CARE_LINE_DISPATCH_SLUG:
        required_names.extend(["source_table.html", "claim_ledger.html"])
    files = [edition_dir / name for name in required_names]
    if all(path.exists() for path in files):
        return files
    return []


def favicon_links() -> str:
    return """  <link rel="icon" href="/assets/favicon.ico" sizes="any">
  <link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16x16.png">
  <link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">"""


def ensure_favicon_links(html_text: str) -> str:
    if 'href="/assets/favicon.ico"' in html_text and 'rel="apple-touch-icon"' in html_text:
        return html_text
    return html_text.replace('  <link rel="stylesheet"', f"{favicon_links()}\n  <link rel=\"stylesheet\"", 1)


def ensure_public_html_favicons(site_root: Path, dry_run: bool, wrote: list[str]) -> None:
    if not site_root.exists():
        return
    for path in sorted(site_root.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        updated = ensure_favicon_links(text)
        if updated == text:
            continue
        wrote.append(str(path))
        if not dry_run:
            path.write_text(updated, encoding="utf-8")


def page(
    title: str,
    canonical: str,
    css_href: str,
    body: str,
    site_name: str = "Dispatches From The Blue Fern Co.",
    *,
    og_type: str = "website",
    description: str | None = None,
    og_title: str | None = None,
    og_image: str | None = None,
    og_image_width: int | None = None,
    og_image_height: int | None = None,
    og_image_alt: str | None = None,
    twitter_title: str | None = None,
) -> str:
    title_meta = (
        f'  <meta property="og:title" content="{html.escape(og_title or title)}">\n'
        f'  <meta name="twitter:title" content="{html.escape(twitter_title or og_title or title)}">\n'
    )
    type_meta = f'  <meta property="og:type" content="{html.escape(og_type)}">\n'
    description_meta = ""
    if description:
        description_meta = (
            f'  <meta name="description" content="{html.escape(description)}">\n'
            f'  <meta property="og:description" content="{html.escape(description)}">\n'
            f'  <meta name="twitter:description" content="{html.escape(description)}">\n'
        )
    image_meta = ""
    if og_image:
        image_meta = f'  <meta property="og:image" content="{html.escape(og_image)}">\n  <meta name="twitter:image" content="{html.escape(og_image)}">\n'
        if og_image_width:
            image_meta += f'  <meta property="og:image:width" content="{og_image_width}">\n'
        if og_image_height:
            image_meta += f'  <meta property="og:image:height" content="{og_image_height}">\n'
        if og_image_alt:
            image_meta += f'  <meta property="og:image:alt" content="{html.escape(og_image_alt)}">\n  <meta name="twitter:image:alt" content="{html.escape(og_image_alt)}">\n'
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <link rel="canonical" href="{html.escape(canonical)}">
{type_meta}{title_meta}{description_meta}{image_meta}  <meta property="og:site_name" content="{html.escape(site_name)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta property="og:url" content="{html.escape(canonical)}">
{favicon_links()}
  <link rel="stylesheet" href="{css_href}">
</head>
<body>
{body}
</body>
</html>
"""


def header(
    brand: str,
    root_prefix: str,
    archive_href: str | None = None,
    section_href: str | None = None,
    *,
    nav_slugs: tuple[str, ...] | None = None,
) -> str:
    root_links = []
    for slug in nav_slugs or ("gaza", "cascadia", "food-line"):
        if not dispatch_public_visible(slug):
            continue
        root_links.append(f'<a href="/{slug}/">{html.escape(DISPATCH_LABELS.get(slug, slug.title()))}</a>')
    nav = "".join(root_links)
    if archive_href:
        section_link = f'<a href="{section_href}">{html.escape(brand)}</a>' if section_href else ""
        nav = f'<a href="/">Dispatches Home</a>{section_link}<a href="{archive_href}">Archive</a><a href="{root_prefix}rss.xml">RSS</a>'
    return f"""  <header class="site-header">
    <a class="brand" href="{root_prefix}index.html">{html.escape(brand)}</a>
    <nav>{nav}</nav>
  </header>"""


def footer(asset_prefix: str) -> str:
    return f"""  <footer class="site-footer">
    <div class="publisher">
      <a href="{BLUE_FERN_URL}/" target="_blank" rel="noopener noreferrer"><img class="publisher-mark" src="/assets/bluefern.png" alt="The Blue Fern Co."></a>
      <p class="publisher-label">Published by <a href="{BLUE_FERN_URL}/" target="_blank" rel="noopener noreferrer">The Blue Fern Company</a></p>
    </div>
  </footer>"""


def render_root(dispatches: list[DispatchConfig]) -> str:
    card_rows: list[str] = []
    summaries = {
        "gaza": "Daily source-backed briefings from Gaza.",
        "american-pressure": AMERICAN_PRESSURE_PUBLIC_DESCRIPTION,
        "food-line": "Daily source-backed food insecurity pressure signals across the United States — where demand, benefit disruption, pantry strain, or access pressure is visible in verified sources.",
    }
    for dispatch in dispatches:
        if dispatch.slug not in {"gaza", "american-pressure"}:
            continue
        card_style = f' style="--dispatch-card-watermark: url(\'/{dispatch.slug}/assets/{dispatch.logo}\');"'
        card_rows.append(
            f"""      <li class="dispatch-card"{card_style}>
        <a href="/{dispatch.slug}/">
          <span class="dispatch-card-watermark" aria-hidden="true"></span>
          <span class="dispatch-card-content">
            <span class="edition-date">{html.escape(summaries.get(dispatch.slug, dispatch.tagline))}</span>
            <strong>{html.escape(dispatch.name)}</strong>
          </span>
        </a>
      </li>"""
        )
    food_line_card = f"""      <li class="dispatch-card" style="--dispatch-card-watermark: url('/food-line/assets/food-line-logo.png');">
        <a href="/food-line/">
          <span class="dispatch-card-watermark" aria-hidden="true"></span>
          <span class="dispatch-card-content">
            <span class="edition-date">{html.escape(summaries["food-line"])}</span>
            <strong>Food Line Dispatch</strong>
          </span>
        </a>
      </li>"""
    card_rows.append(food_line_card)
    cards = "\n".join(card_rows)
    body = f"""{header("Dispatches From The Blue Fern Co.", "", nav_slugs=("gaza", "american-pressure", "food-line"))}
  <main class="home">
    <section class="hero root-hero">
      <img class="root-masthead" src="assets/{ROOT_MASTHEAD_ASSET}" alt="Dispatches From The Blue Fern Co.">
    </section>
    <p class="lede">{ROOT_DESCRIPTION}</p>
    <ul class="dispatch-grid">
{cards}
    </ul>
  </main>
{footer("")}"""
    return page("Dispatches From The Blue Fern Co.", f"{BASE_URL}/", "assets/site.css", body)


def render_dispatch_index(dispatch: DispatchConfig) -> str:
    signal_pack_note = ""
    if dispatch.slug == "cascadia":
        signal_pack_note = (
            "\n    <section><h2>Signal Pack / Coming Soon</h2>"
            "<p><strong>Cascadia Signal Pack</strong><br>Coming soon.</p></section>"
            '\n    <section><h2>Detention Watch</h2><p><a href="/cascadia/detention-watch/">Open Detention Watch</a></p></section>'
        )
    description = (
        CASCADIA_PUBLIC_DESCRIPTION
        if dispatch.slug == "cascadia"
        else AMERICAN_PRESSURE_PUBLIC_DESCRIPTION
        if dispatch.slug == "american-pressure"
        else CARE_LINE_PUBLIC_DESCRIPTION
        if dispatch.slug == CARE_LINE_DISPATCH_SLUG
        else "Structured briefings compiled from traceable source records."
    )
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="home">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">{html.escape(dispatch.tagline)}</p>
    <p class="lede">{html.escape(description)}</p>
    <p><a href="archive.html">Browse the Care Line archive</a></p>
    <p><a href="editions/{dispatch.edition_date}/">Read the latest briefing</a></p>
    <p><a href="editions/{dispatch.edition_date}/source_table.html">Open the source table</a> | <a href="editions/{dispatch.edition_date}/claim_ledger.html">Open the claim ledger</a></p>
    <h2>Recent Editions</h2>
    <ul class="edition-list">
      <li><span class="edition-date">{dispatch.edition_date}</span><a href="editions/{dispatch.edition_date}/">{html.escape(CARE_LINE_DISPATCH_TAGLINE)}</a></li>
    </ul>
  </main>
{footer("")}"""
        return page(dispatch.name, f"{BASE_URL}/{dispatch.slug}/", "assets/site.css", body, dispatch.name)
    body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="home">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">{html.escape(dispatch.tagline)} archive</p>
    <p class="lede">{html.escape(description)}</p>
    <p><a href="editions/{dispatch.edition_date}/">Read the latest briefing</a></p>
    {signal_pack_note}
    <h2>Recent Editions</h2>
    <ul class="edition-list">
      <li><span class="edition-date">{dispatch.edition_date}</span><a href="editions/{dispatch.edition_date}/">{html.escape(dispatch.name)} - {dispatch.edition_date}</a></li>
    </ul>
  </main>
{footer("")}"""
    return page(dispatch.name, f"{BASE_URL}/{dispatch.slug}/", "assets/site.css", body, dispatch.name)


def is_weekly_cascadia_manifest(manifest: dict[str, Any], edition_date: str) -> bool:
    if manifest.get("dispatch_slug") != "cascadia":
        return False
    if manifest.get("edition_date") and manifest.get("edition_date") != edition_date:
        return False
    weekly_markers = {
        str(manifest.get("briefing_type") or "").strip().lower(),
        str(manifest.get("cadence") or "").strip().lower(),
        str(manifest.get("edition_type") or "").strip().lower(),
    }
    if "weekly" not in weekly_markers:
        return False
    coverage_start = str(manifest.get("coverage_start") or "").strip()
    coverage_end = str(manifest.get("coverage_end") or "").strip()
    if not coverage_start or not coverage_end:
        return False
    if coverage_end != edition_date:
        return False
    coverage_label = str(manifest.get("coverage_label") or manifest.get("public_coverage_label") or "").strip()
    if not coverage_label:
        return False
    return True


def _food_line_public_edition_listability_report(site_root: Path, edition_date: str) -> dict[str, Any]:
    edition_dir = site_root / "food-line" / "editions" / edition_date
    manifest_path = edition_dir / "edition_manifest.json"
    freshness_keys = (
        "public_rendered",
        "edition_mode",
        "source_freshness_status",
        "freshness_window_days",
        "stale_public_story_count",
        "excluded_stale_source_count",
        "stale_source_ids",
    )
    report: dict[str, Any] = {
        "dispatch_slug": "food-line",
        "edition_date": edition_date,
        "edition_dir": str(edition_dir),
        "manifest_path": str(manifest_path),
        "manifest_exists": manifest_path.exists(),
        "manifest_valid_json": False,
        "manifest_is_object": False,
        "dispatch_slug_value": "",
        "edition_date_value": "",
        "public_rendered": False,
        "edition_mode": "",
        "source_freshness_status": "",
        "freshness_window_days": None,
        "qualified_primary_count": None,
        "skip_reason": "",
        "listable": False,
        "missing_required_fields": list(freshness_keys),
        "false_or_invalid_fields": [],
        "reasons": [],
    }
    if not manifest_path.exists():
        report["reasons"].append("manifest missing")
        return report
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        report["manifest_valid_json"] = True
    except (OSError, json.JSONDecodeError) as exc:
        report["reasons"].append(f"manifest invalid JSON: {exc}")
        return report
    if not isinstance(manifest, dict):
        report["reasons"].append("manifest is not an object")
        return report
    report["manifest_is_object"] = True
    report["dispatch_slug_value"] = str(manifest.get("dispatch_slug") or "")
    report["edition_date_value"] = str(manifest.get("edition_date") or "")
    report["public_rendered"] = manifest.get("public_rendered") is True
    report["edition_mode"] = str(manifest.get("edition_mode") or "").strip()
    report["source_freshness_status"] = str(manifest.get("source_freshness_status") or "").strip()
    report["skip_reason"] = str(manifest.get("skip_reason") or "").strip()
    historical_retrospective = (
        report["edition_mode"] == "historical_retrospective"
        and manifest.get("retrospective") is True
        and bool(str(manifest.get("retrospective_disclosure") or "").strip())
        and bool(str(manifest.get("published_at") or "").strip())
        and manifest.get("publication_approval") is True
    )
    try:
        operator_recovery_story_count = int(manifest.get("story_count") or 0)
        operator_recovery_source_count = int(manifest.get("source_count") or 0)
    except (TypeError, ValueError):
        operator_recovery_story_count = 0
        operator_recovery_source_count = 0
    operator_recovery_publication = (
        str(manifest.get("publication_mode") or "").strip() == "recovery-disclosed current publication"
        and str(manifest.get("publication_status") or "").strip().startswith("published")
        and str(manifest.get("placement") or "").strip().endswith("not a September 10 normal-production edition")
        and operator_recovery_story_count > 0
        and operator_recovery_source_count > 0
    )
    report["missing_required_fields"] = [field for field in freshness_keys if field not in manifest]
    if report["dispatch_slug_value"] != "food-line":
        report["false_or_invalid_fields"].append("dispatch_slug")
        report["reasons"].append(f"dispatch_slug must be food-line (found {report['dispatch_slug_value'] or 'missing'})")
    if report["edition_date_value"] and report["edition_date_value"] != edition_date:
        report["false_or_invalid_fields"].append("edition_date")
        report["reasons"].append(f"edition_date mismatch: {report['edition_date_value']} != {edition_date}")
    if not report["public_rendered"] and not operator_recovery_publication:
        report["false_or_invalid_fields"].append("public_rendered")
        report["reasons"].append("public_rendered is false")
    if not report["source_freshness_status"] and not operator_recovery_publication:
        report["false_or_invalid_fields"].append("source_freshness_status")
        report["reasons"].append("source_freshness_status is missing or empty")
    try:
        freshness_window_days = int(manifest.get("freshness_window_days") or 0)
    except (TypeError, ValueError):
        freshness_window_days = None
        report["false_or_invalid_fields"].append("freshness_window_days")
        report["reasons"].append("freshness_window_days is missing or invalid")
    else:
        report["freshness_window_days"] = freshness_window_days
        if freshness_window_days <= 0 and not historical_retrospective and not operator_recovery_publication:
            report["false_or_invalid_fields"].append("freshness_window_days")
            report["reasons"].append("freshness_window_days must be greater than zero")
    try:
        qualified_primary_count = int(manifest.get("qualified_primary_count") or 0)
    except (TypeError, ValueError):
        qualified_primary_count = None
        report["false_or_invalid_fields"].append("qualified_primary_count")
        report["reasons"].append("qualified_primary_count is missing or invalid")
    else:
        report["qualified_primary_count"] = qualified_primary_count
        if report["edition_mode"] == "no_current_update":
            if qualified_primary_count != 0:
                report["false_or_invalid_fields"].append("qualified_primary_count")
                report["reasons"].append("no_current_update editions require qualified_primary_count to equal 0")
        elif qualified_primary_count <= 0 and not operator_recovery_publication:
            report["false_or_invalid_fields"].append("qualified_primary_count")
            report["reasons"].append("current_update editions require qualified_primary_count greater than 0")
        elif report["edition_mode"] not in {"current_update", "historical_retrospective"} and not operator_recovery_publication:
            report["false_or_invalid_fields"].append("edition_mode")
            report["reasons"].append(f"edition_mode must be current_update for public Food Line editions (found {report['edition_mode'] or 'missing'})")
    if report["skip_reason"]:
        report["false_or_invalid_fields"].append("skip_reason")
        report["reasons"].append("skip_reason is set")
    report["listable"] = (
        report["manifest_exists"]
        and report["manifest_valid_json"]
        and report["manifest_is_object"]
        and report["dispatch_slug_value"] == "food-line"
        and (not report["edition_date_value"] or report["edition_date_value"] == edition_date)
        and (report["public_rendered"] is True or operator_recovery_publication)
        and (report["source_freshness_status"] != "" or operator_recovery_publication)
        and report["freshness_window_days"] is not None
        and (int(report["freshness_window_days"]) > 0 or historical_retrospective or operator_recovery_publication)
        and report["qualified_primary_count"] is not None
        and (
            (report["edition_mode"] == "no_current_update" and int(report["qualified_primary_count"]) == 0)
            or (report["edition_mode"] == "current_update" and int(report["qualified_primary_count"]) > 0)
            or (historical_retrospective and int(report["qualified_primary_count"]) > 0)
            or operator_recovery_publication
        )
        and (report["edition_mode"] in {"current_update", "no_current_update", "historical_retrospective"} or operator_recovery_publication)
        and not report["skip_reason"]
    )
    return report


def public_edition_is_listable(site_root: Path, slug: str, edition_date: str) -> bool:
    if slug == "food-line":
        return bool(_food_line_public_edition_listability_report(site_root, edition_date).get("listable"))
    if slug == CARE_LINE_DISPATCH_SLUG:
        return bool(care_line_public_edition_report(site_root, edition_date).get("listable"))
    if slug == "gaza":
        return _gaza_public_edition_is_listable(site_root, edition_date)
    if slug == "food-line":
        return bool(_food_line_public_edition_listability_report(site_root, edition_date).get("listable"))
    if slug == CARE_LINE_DISPATCH_SLUG:
        return bool(care_line_public_edition_report(site_root, edition_date).get("listable"))
    if slug == "american-pressure":
        manifest_path = site_root / slug / "editions" / edition_date / "edition_manifest.json"
        index_path = site_root / slug / "editions" / edition_date / "index.html"
        sources_manifest_path = site_root / slug / "editions" / edition_date / "sources_manifest.json"
        curation_manifest_path = site_root / slug / "editions" / edition_date / "curation_manifest.json"
        if not index_path.exists() or not sources_manifest_path.exists() or not curation_manifest_path.exists():
            return False
        failed_markers = ["failed_run.json", "run_failed.json", ".failed"]
        for marker in failed_markers:
            if (site_root / slug / "editions" / edition_date / marker).exists():
                return False
        if not manifest_path.exists():
            return False
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(manifest, dict):
            return False
        if manifest.get("dispatch_slug") != "american-pressure":
            return False
        if manifest.get("edition_date") and manifest.get("edition_date") != edition_date:
            return False
        if manifest.get("public_exposed") is False:
            return False
        if manifest.get("is_free_public") is False:
            return False
        if manifest.get("unpublishable") is True:
            return False
        week_start_date = str(manifest.get("week_start_date") or "").strip()
        week_end_date = str(manifest.get("week_end_date") or "").strip()
        display_date_range = str(manifest.get("display_date_range") or "").strip()
        if not week_start_date or not week_end_date or not display_date_range:
            return False
        if week_end_date != edition_date:
            return False
        try:
            if datetime.strptime(week_end_date, "%Y-%m-%d").weekday() != 5:
                return False
        except ValueError:
            return False
        source_count = int(manifest.get("source_count", 0) or 0)
        story_count = int(manifest.get("story_count", 0) or 0)
        if source_count <= 0 or story_count <= 0:
            return False
        if any(str(item).strip() for item in (manifest.get("errors") or [])):
            return False
        try:
            sources_payload = json.loads(sources_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(sources_payload, list):
            return False
        try:
            curation_payload = json.loads(curation_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        stories_payload: list[dict[str, Any]] = []
        if isinstance(curation_payload, dict):
            raw_stories = curation_payload.get("stories")
            if isinstance(raw_stories, list):
                stories_payload = [row for row in raw_stories if isinstance(row, dict)]
        elif isinstance(curation_payload, list):
            stories_payload = [row for row in curation_payload if isinstance(row, dict)]
        if len(sources_payload) <= 0 or len(stories_payload) <= 0:
            return False
        has_visible_source_links = any(
            str((row or {}).get("url") or "").strip().startswith(("http://", "https://"))
            for row in sources_payload if isinstance(row, dict)
        )
        if not has_visible_source_links:
            return False
        return True
    if slug != "cascadia":
        return True
    manifest_path = site_root / slug / "editions" / edition_date / "edition_manifest.json"
    index_path = site_root / slug / "editions" / edition_date / "index.html"
    sources_manifest_path = site_root / slug / "editions" / edition_date / "sources_manifest.json"
    curation_manifest_path = site_root / slug / "editions" / edition_date / "curation_manifest.json"
    if not index_path.exists() or not sources_manifest_path.exists() or not curation_manifest_path.exists():
        return False
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    weekly_manifest = is_weekly_cascadia_manifest(manifest, edition_date)
    if not weekly_manifest:
        weekly_markers = {
            str(manifest.get("briefing_type") or "").strip().lower(),
            str(manifest.get("cadence") or "").strip().lower(),
            str(manifest.get("edition_type") or "").strip().lower(),
        }
        source_count = int(manifest.get("source_count", 0) or 0)
        story_count = int(manifest.get("story_count", 0) or 0)
        if "weekly" not in weekly_markers or source_count <= 0 or story_count <= 0:
            return False
    if "public_story_count" not in manifest:
        # Backward-compatible weekly manifests created before this field existed.
        return True
    public_story_count = int(manifest.get("public_story_count", 0) or 0)
    if public_story_count > 0:
        return True
    source_count = int(manifest.get("source_count", 0) or 0)
    story_count = int(manifest.get("story_count", 0) or 0)
    if source_count > 0 and story_count > 0:
        return True
    # Zero-story weeks are listable only when explicitly marked as review-credible.
    if manifest.get("minimum_review_threshold_met") is True:
        return True
    if str(manifest.get("zero_story_review_status") or "").strip().lower() == "credible":
        return True
    return False


def _food_line_public_edition_skip_warning(report: dict[str, Any]) -> str:
    edition_date = str(report.get("edition_date") or "").strip() or "unknown-date"
    manifest_path = str(report.get("manifest_path") or "").strip() or "unknown manifest"
    dispatch_slug = str(report.get("dispatch_slug_value") or report.get("dispatch_slug") or "").strip() or "missing"
    manifest_exists = "yes" if report.get("manifest_exists") else "no"
    listable = "yes" if report.get("listable") else "no"
    public_rendered = "yes" if report.get("public_rendered") else "no"
    missing_fields = ", ".join(str(item) for item in (report.get("missing_required_fields") or []) if str(item).strip()) or "none"
    false_fields = ", ".join(str(item) for item in (report.get("false_or_invalid_fields") or []) if str(item).strip()) or "none"
    reasons = "; ".join(str(item) for item in (report.get("reasons") or []) if str(item).strip()) or "no specific reason recorded"
    return (
        f"Food Line edition {edition_date} was not copied to Pages. "
        f"manifest_path={manifest_path}; manifest_exists={manifest_exists}; dispatch_slug={dispatch_slug}; "
        f"public_rendered={public_rendered}; public_edition_is_listable={listable}; "
        f"missing_required_fields={missing_fields}; false_or_invalid_fields={false_fields}; reasons={reasons}"
    )


def public_edition_manifest(site_root: Path, slug: str, edition_date: str) -> dict[str, Any]:
    manifest_path = site_root / slug / "editions" / edition_date / "edition_manifest.json"
    if not manifest_path.exists():
        return {}
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _pages_repo_root_for_site_root(site_root: Path, pages_repo: Path | None = None) -> Path | None:
    if pages_repo is not None:
        resolved_pages_repo = pages_repo.resolve()
        return resolved_pages_repo if resolved_pages_repo.exists() else None
    try:
        repo_root = site_root.parents[1]
    except IndexError:
        return None
    pages_repo = repo_root / "bluefern-dispatches-pages"
    return pages_repo if pages_repo.exists() else None


def _gaza_public_edition_dirs(site_root: Path, pages_repo: Path | None = None) -> list[Path]:
    editions_root = site_root / "gaza" / "editions"
    roots = [editions_root]
    pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    if pages_repo is not None:
        pages_editions_root = pages_repo / "gaza" / "editions"
        if pages_editions_root.resolve(strict=False) not in {root.resolve(strict=False) for root in roots}:
            roots.append(pages_editions_root)
    return [root for root in roots if root.exists()]


def _pages_repo_ref_contains_path(pages_repo: Path, rel_path: Path, ref: str) -> bool:
    if _pages_repo_is_fake_worktree(pages_repo):
        return (pages_repo / rel_path).exists()
    if not (pages_repo / ".git").exists():
        return True
    return run_git(["cat-file", "-e", f"{ref}:{rel_path.as_posix()}"], pages_repo).returncode == 0


def _pages_repo_authoritative_ref(pages_repo: Path) -> str:
    if _pages_repo_is_fake_worktree(pages_repo) or not (pages_repo / ".git").exists():
        return "HEAD"
    if run_git(["rev-parse", "--verify", "--quiet", "origin/gh-pages"], pages_repo).returncode == 0:
        return "origin/gh-pages"
    return "HEAD"


def _gaza_pages_correction_only_edition_dir(
    pages_repo: Path | None,
    edition_date: str,
) -> Path | None:
    """Return a Pages correction record only when its public identity is authoritative.

    A date in archive/RSS is not sufficient authorization.  The Pages edition
    must be an explicit private correction preview with saved evidence,
    required public artifacts, and a committed index on the authoritative
    Pages ref.  Normal zero-story/no-update output never satisfies this test.
    """
    if pages_repo is None:
        return None
    pages_repo = pages_repo.resolve()
    edition_dir = pages_repo / "gaza" / "editions" / edition_date
    if not edition_dir.exists() or not _edition_has_required_public_artifacts(edition_dir):
        return None
    try:
        manifest = json.loads((edition_dir / "edition_manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(manifest, dict):
        return None
    try:
        source_count = int(manifest.get("source_count", 0) or 0)
        story_count = int(manifest.get("story_count", 0) or 0)
        saved_source_count = int(manifest.get("saved_source_count", 0) or 0)
    except (TypeError, ValueError):
        return None
    if (
        manifest.get("dispatch_slug") != "gaza"
        or manifest.get("edition_date") != edition_date
        or manifest.get("publication_state") != "private_correction_preview"
        or manifest.get("public_exposed") is not False
        or manifest.get("publication_authorized") is not False
        or source_count != 0
        or story_count != 0
        or saved_source_count <= 0
        or not isinstance(manifest.get("corrections"), list)
        or not manifest.get("corrections")
    ):
        return None
    rel_index = Path("gaza") / "editions" / edition_date / "index.html"
    if not _pages_repo_ref_contains_path(pages_repo, rel_index, _pages_repo_authoritative_ref(pages_repo)):
        return None
    if not _gaza_pages_repo_has_public_history_date(pages_repo, edition_date):
        return None
    return edition_dir


def _gaza_edition_dirs_byte_equal(left: Path, right: Path) -> bool:
    if not left.exists() or not right.exists():
        return False
    left_files = {
        path.relative_to(left).as_posix(): path
        for path in left.rglob("*")
        if path.is_file()
    }
    right_files = {
        path.relative_to(right).as_posix(): path
        for path in right.rglob("*")
        if path.is_file()
    }
    if set(left_files) != set(right_files):
        return False
    return all(left_files[relative].read_bytes() == right_files[relative].read_bytes() for relative in left_files)


def _gaza_public_edition_dir_is_valid(
    site_root: Path,
    edition_date: str,
    edition_dir: Path,
    *,
    local_edition_dir: Path,
) -> bool:
    repo_root = site_root.parents[1]
    manifest_path = edition_dir / "edition_manifest.json"
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(manifest, dict):
        return False
    errors = manifest.get("errors")
    if isinstance(errors, list) and any(
        "No new source-backed Gaza developments after cross-edition dedupe" in str(item)
        for item in errors
    ):
        return False
    sources_manifest_path = edition_dir / "sources_manifest.json"
    curation_manifest_path = edition_dir / "curation_manifest.json"
    sources_payload: list[dict[str, Any]] | None = None
    curation_payload: list[dict[str, Any]] | None = None
    if sources_manifest_path.exists():
        try:
            loaded = json.loads(sources_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if isinstance(loaded, list):
            sources_payload = loaded
    if curation_manifest_path.exists():
        try:
            loaded = json.loads(curation_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if isinstance(loaded, list):
            curation_payload = loaded
    source_count = len(sources_payload) if sources_payload is not None else int(manifest.get("source_count", 0) or 0)
    story_count = len(curation_payload) if curation_payload is not None else int(manifest.get("story_count", 0) or 0)
    if source_count <= 0 or story_count <= 0:
        return False
    # A Pages edition is an immutable publication record. Do not let a later
    # same-date runner attempt's mutable dedupe report invalidate it.
    dedupe_path = (
        repo_root / "data" / "dispatches" / "gaza" / "editions" / edition_date / "dedupe_report.json"
        if edition_dir == local_edition_dir
        else None
    )
    if dedupe_path is not None and dedupe_path.exists():
        try:
            dedupe_payload = json.loads(dedupe_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        input_count = int(dedupe_payload.get("input_candidate_count", 0) or 0)
        kept_count = int(dedupe_payload.get("kept_candidate_count", 0) or 0)
        if input_count > 0 and kept_count == 0:
            return False
    return True


def _gaza_no_update_entry_for_date(site_root: Path, edition_date: str) -> GazaNoUpdateEntry | None:
    for entry in discover_gaza_no_update_entries(site_root):
        if entry.date == edition_date:
            return entry
    return None


def _gaza_pages_repo_has_committed_public_edition(
    site_root: Path,
    edition_date: str,
    pages_repo: Path | None = None,
) -> bool:
    pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    if pages_repo is None:
        return False
    local_edition_dir = site_root / "gaza" / "editions" / edition_date
    pages_edition_dir = pages_repo / "gaza" / "editions" / edition_date
    if not pages_edition_dir.exists():
        return False
    rel_index = Path("gaza") / "editions" / edition_date / "index.html"
    if not _pages_repo_ref_contains_path(pages_repo, rel_index, _pages_repo_authoritative_ref(pages_repo)):
        return False
    return _gaza_public_edition_dir_is_valid(
        site_root,
        edition_date,
        pages_edition_dir,
        local_edition_dir=local_edition_dir,
    )


def _gaza_no_update_supersedes_edition(
    site_root: Path,
    edition_date: str,
    pages_repo: Path | None = None,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> bool:
    if _gaza_no_update_entry_for_date(site_root, edition_date) is None:
        return False
    pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    if _gaza_pages_correction_only_edition_dir(pages_repo, edition_date) is not None:
        return False
    if edition_date in set(gaza_publication_dates):
        local_edition_dir = site_root / "gaza" / "editions" / edition_date
        if _gaza_public_edition_dir_is_valid(
            site_root,
            edition_date,
            local_edition_dir,
            local_edition_dir=local_edition_dir,
        ):
            return False
    return not _gaza_pages_repo_has_committed_public_edition(site_root, edition_date, pages_repo)


def _gaza_public_edition_is_listable(
    site_root: Path,
    edition_date: str,
    pages_repo: Path | None = None,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> bool:
    pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    correction_dir = _gaza_pages_correction_only_edition_dir(pages_repo, edition_date)
    if correction_dir is not None:
        local_edition_dir = site_root / "gaza" / "editions" / edition_date
        return not local_edition_dir.exists() or _gaza_edition_dirs_byte_equal(local_edition_dir, correction_dir)
    if _gaza_no_update_supersedes_edition(
        site_root,
        edition_date,
        pages_repo,
        gaza_publication_dates=gaza_publication_dates,
    ):
        return False
    local_edition_dir = site_root / "gaza" / "editions" / edition_date
    candidate_dirs = [local_edition_dir]
    if pages_repo is not None:
        pages_edition_dir = pages_repo / "gaza" / "editions" / edition_date
        candidate_dirs.append(pages_edition_dir)
    for edition_dir in candidate_dirs:
        if not edition_dir.exists():
            continue
        if _gaza_public_edition_dir_is_valid(
            site_root,
            edition_date,
            edition_dir,
            local_edition_dir=local_edition_dir,
        ):
            return True
    return False


def _load_json_file(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _gaza_historical_catchup_entry(package_dir: Path) -> GazaHistoricalCatchupEntry | None:
    catchup_id = package_dir.name
    if not GAZA_HISTORICAL_CATCHUP_ID_RE.fullmatch(catchup_id):
        return None
    if any(not (package_dir / filename).is_file() for filename in GAZA_HISTORICAL_CATCHUP_REQUIRED_FILES):
        return None
    manifest = _load_json_file(package_dir / "edition_manifest.json")
    sources = _load_json_file(package_dir / "sources_manifest.json")
    curation = _load_json_file(package_dir / "curation_manifest.json")
    dedupe = _load_json_file(package_dir / "dedupe_report.json")
    if not isinstance(manifest, dict) or not isinstance(sources, list) or not isinstance(curation, list) or not isinstance(dedupe, dict):
        return None

    publication_date = str(manifest.get("edition_date") or "").strip()
    published_at = str(manifest.get("published_at") or "").strip()
    public_path = f"gaza/catchups/{catchup_id}/"
    public_url = f"{BASE_URL}/{public_path}"
    approval_path = f"approvals/gaza/{catchup_id}-approval-v2.json"
    try:
        datetime.strptime(publication_date, "%Y-%m-%d")
        published_datetime = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if published_datetime.tzinfo is None:
        return None

    if any(
        (
            manifest.get("schema_version") != "gaza_historical_catchup_edition_v2",
            manifest.get("dispatch_slug") != "gaza",
            manifest.get("briefing_type") != "historical_catchup",
            manifest.get("catchup_id") != catchup_id,
            manifest.get("approval_path") != approval_path,
            manifest.get("public_path") != public_path,
            manifest.get("public_url") != public_url,
            manifest.get("public_exposed") is not True,
            manifest.get("audio_authorized") is not False,
            manifest.get("social_authorized") is not False,
            dedupe.get("schema_version") != "gaza_historical_catchup_dedupe_v1",
            dedupe.get("catchup_id") != catchup_id,
            dedupe.get("publication_date") != publication_date,
        )
    ):
        return None
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("approval_commit") or "")):
        return None
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("source_head") or "")):
        return None
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("pages_pre_publish_head") or "")):
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("approval_sha256") or "")):
        return None

    story_count = int(manifest.get("story_count", 0) or 0)
    source_count = int(manifest.get("source_count", 0) or 0)
    if story_count <= 0 or source_count <= 0 or len(curation) != story_count or len(sources) != source_count:
        return None
    candidate_ids = [str(item.get("historical_candidate_id") or "").strip() for item in curation if isinstance(item, dict)]
    fingerprints = [str(item.get("event_fingerprint") or "").strip() for item in curation if isinstance(item, dict)]
    story_ids = [str(item.get("story_id") or "").strip() for item in curation if isinstance(item, dict)]
    if not all(candidate_ids) or not all(fingerprints) or not all(story_ids):
        return None
    if len(set(candidate_ids)) != story_count or len(set(fingerprints)) != story_count or len(set(story_ids)) != story_count:
        return None
    if any(
        item.get("historical_catchup") is not True
        or item.get("historical_catchup_id") != catchup_id
        or item.get("included_in_public_summary") is not True
        or item.get("public_url") != public_url
        for item in curation
        if isinstance(item, dict)
    ):
        return None
    dedupe_candidates = [str(item) for item in dedupe.get("candidate_ids") or []]
    dedupe_fingerprints = [str(item) for item in dedupe.get("event_fingerprints") or []]
    if set(dedupe_candidates) != set(candidate_ids) or set(dedupe_fingerprints) != set(fingerprints):
        return None
    if int(dedupe.get("input_candidate_count", 0) or 0) < story_count:
        return None
    if int(dedupe.get("kept_candidate_count", 0) or 0) != story_count:
        return None
    source_candidates = {
        str(item.get("historical_candidate_id") or "").strip()
        for item in sources
        if isinstance(item, dict)
    }
    source_fingerprints = {
        str(item.get("event_fingerprint") or "").strip()
        for item in sources
        if isinstance(item, dict)
    }
    if not set(candidate_ids).issubset(source_candidates) or not set(fingerprints).issubset(source_fingerprints):
        return None
    if public_url not in _read_text_if_exists(package_dir / "index.html"):
        return None

    title = str(manifest.get("edition_title") or "").strip()
    description = str(manifest.get("retrospective_disclosure") or "").strip()
    if not title or not description:
        return None
    return GazaHistoricalCatchupEntry(
        catchup_id=catchup_id,
        publication_date=publication_date,
        published_at=published_at,
        public_path=public_path,
        public_url=public_url,
        title=title,
        description=description,
    )


def discover_gaza_historical_catchups(
    site_root: Path,
    *,
    pages_repo: Path | None = None,
    max_public_date: str | None = None,
) -> list[GazaHistoricalCatchupEntry]:
    roots: list[Path] = []
    resolved_pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    if resolved_pages_repo is not None:
        roots.append(resolved_pages_repo / "gaza" / "catchups")
    roots.append(site_root / "gaza" / "catchups")
    entries: dict[str, GazaHistoricalCatchupEntry] = {}
    for root in roots:
        if not root.exists():
            continue
        for package_dir in sorted(root.iterdir()):
            if not package_dir.is_dir() or package_dir.name in entries:
                continue
            entry = _gaza_historical_catchup_entry(package_dir)
            if entry is None or (max_public_date and entry.publication_date > max_public_date):
                continue
            entries[entry.catchup_id] = entry
    return sorted(
        entries.values(),
        key=lambda entry: (entry.publication_date, entry.published_at, entry.catchup_id),
        reverse=True,
    )


def _read_text_if_exists(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_gaza_public_history_dates(text: str) -> set[str]:
    return set(GAZA_PUBLIC_HISTORY_DATE_RE.findall(text))


def _extract_gaza_no_update_history_dates(public_root: Path) -> set[str]:
    return {entry.date for entry in discover_gaza_no_update_entries(public_root)}


def _extract_gaza_public_history_catchups(text: str) -> set[str]:
    return set(GAZA_PUBLIC_HISTORY_CATCHUP_RE.findall(text))


def _extract_gaza_audio_index_dates(text: str) -> set[str]:
    return set(GAZA_AUDIO_INDEX_DATE_RE.findall(text))


def _extract_gaza_audio_feed_dates(text: str) -> set[str]:
    return set(GAZA_AUDIO_PODCAST_DATE_RE.findall(text))


def _gaza_public_surface_date_sets(public_root: Path, *, audio_root: Path | None = None) -> dict[str, set[str]]:
    gaza_root = public_root / "gaza"
    audio_source_root = audio_root if audio_root is not None else gaza_root
    no_update_dates = _extract_gaza_no_update_history_dates(public_root)
    surface_paths: dict[str, tuple[Path, Any]] = {
        "gaza/archive.html": (gaza_root / "archive.html", _extract_gaza_public_history_dates),
        "gaza/rss.xml": (gaza_root / "rss.xml", _extract_gaza_public_history_dates),
        "gaza/audio/index.html": (audio_source_root / "audio" / "index.html", _extract_gaza_audio_index_dates),
        "gaza/audio/podcast.xml": (audio_source_root / "audio" / "podcast.xml", _extract_gaza_audio_feed_dates),
        "gaza/podcast.xml": (audio_source_root / "podcast.xml", _extract_gaza_audio_feed_dates),
    }
    result: dict[str, set[str]] = {}
    for surface, (path, extractor) in surface_paths.items():
        result[surface] = extractor(_read_text_if_exists(path))
    result["gaza/archive.html"] |= no_update_dates
    return result


def _gaza_pages_repo_has_public_history_date(pages_repo: Path, edition_date: str) -> bool:
    surfaces = _gaza_public_surface_date_sets(pages_repo)
    return (
        edition_date in surfaces.get("gaza/archive.html", set())
        and edition_date in surfaces.get("gaza/rss.xml", set())
    )


def _gaza_public_surface_catchup_sets(public_root: Path) -> dict[str, set[str]]:
    gaza_root = public_root / "gaza"
    return {
        "gaza/index.html": _extract_gaza_public_history_catchups(_read_text_if_exists(gaza_root / "index.html")),
        "gaza/archive.html": _extract_gaza_public_history_catchups(_read_text_if_exists(gaza_root / "archive.html")),
        "gaza/rss.xml": _extract_gaza_public_history_catchups(_read_text_if_exists(gaza_root / "rss.xml")),
    }


def _gaza_public_surface_history_diagnostics(
    previous_root: Path,
    current_root: Path,
    *,
    current_audio_root: Path | None = None,
) -> list[dict[str, Any]]:
    diagnostics: list[dict[str, Any]] = []
    previous = _gaza_public_surface_date_sets(previous_root)
    current = _gaza_public_surface_date_sets(current_root, audio_root=current_audio_root)
    previous_catchups = _gaza_public_surface_catchup_sets(previous_root)
    current_catchups = _gaza_public_surface_catchup_sets(current_root)
    for surface in sorted(previous.keys() | current.keys() | previous_catchups.keys() | current_catchups.keys()):
        before_dates = previous.get(surface, set())
        after_dates = current.get(surface, set())
        before_catchups = previous_catchups.get(surface, set())
        after_catchups = current_catchups.get(surface, set())
        dropped_dates = sorted(before_dates - after_dates, reverse=True)
        added_dates = sorted(after_dates - before_dates, reverse=True)
        dropped_catchups = sorted(before_catchups - after_catchups)
        diagnostics.append(
            {
                "surface": surface,
                "previous_count": len(before_dates),
                "current_count": len(after_dates),
                "preserved_dates": sorted(before_dates & after_dates, reverse=True),
                "added_dates": added_dates,
                "dropped_dates": dropped_dates,
                "preserved_catchups": sorted(before_catchups & after_catchups),
                "added_catchups": sorted(after_catchups - before_catchups),
                "dropped_catchups": dropped_catchups,
                "ok": not dropped_dates and not dropped_catchups,
            }
        )
    return diagnostics


def _care_line_public_surface_date_sets(public_root: Path) -> dict[str, set[str]]:
    care_line_root = public_root / CARE_LINE_DISPATCH_SLUG
    edition_pattern = re.compile(
        rf"(?:/{re.escape(CARE_LINE_DISPATCH_SLUG)}/)?editions/(\d{{4}}-\d{{2}}-\d{{2}})/"
    )
    return {
        f"{CARE_LINE_DISPATCH_SLUG}/archive.html": set(
            edition_pattern.findall(_read_text_if_exists(care_line_root / "archive.html"))
        ),
        f"{CARE_LINE_DISPATCH_SLUG}/rss.xml": set(
            edition_pattern.findall(_read_text_if_exists(care_line_root / "rss.xml"))
        ),
    }


def _care_line_public_surface_history_diagnostics(
    previous_root: Path,
    current_root: Path,
) -> list[dict[str, Any]]:
    diagnostics: list[dict[str, Any]] = []
    previous = _care_line_public_surface_date_sets(previous_root)
    current = _care_line_public_surface_date_sets(current_root)
    for surface in sorted(previous.keys() | current.keys()):
        before_dates = previous.get(surface, set())
        after_dates = current.get(surface, set())
        dropped_dates = sorted(before_dates - after_dates, reverse=True)
        diagnostics.append(
            {
                "surface": surface,
                "previous_count": len(before_dates),
                "current_count": len(after_dates),
                "preserved_dates": sorted(before_dates & after_dates, reverse=True),
                "added_dates": sorted(after_dates - before_dates, reverse=True),
                "dropped_dates": dropped_dates,
                "ok": not dropped_dates,
            }
        )
    return diagnostics


def _gaza_homepage_recent_edition_dates_from_html(html_text: str) -> list[str]:
    if not html_text:
        return []
    dates: list[str] = []
    seen: set[str] = set()
    for match in GAZA_HOME_EDITION_LIST_RE.finditer(html_text):
        classes = set(str(match.group("class") or "").split())
        if "gaza-check-list" in classes:
            continue
        block = match.group("body")
        for edition_date in GAZA_PUBLIC_HISTORY_DATE_RE.findall(block):
            if edition_date in seen:
                continue
            seen.add(edition_date)
            dates.append(edition_date)
    return dates


def _gaza_homepage_recent_edition_guard(
    previous_homepage_html: str,
    current_homepage_html: str,
    recent_dates: list[str],
    *,
    allow_listing_shrink: bool = False,
) -> dict[str, Any]:
    old_dates = _gaza_homepage_recent_edition_dates_from_html(previous_homepage_html)
    new_dates = _gaza_homepage_recent_edition_dates_from_html(current_homepage_html)
    added_dates = [date for date in new_dates if date not in old_dates]
    removed_dates = [date for date in old_dates if date not in new_dates]
    latest_expected_date = recent_dates[0] if recent_dates else (new_dates[0] if new_dates else "")
    decision = "allowed"
    reasons: list[str] = []
    if not allow_listing_shrink:
        baseline_is_healthy = len(old_dates) >= GAZA_HOME_RECENT_EDITION_MIN
        if not new_dates:
            reasons.append("homepage recent-editions list is empty")
        if baseline_is_healthy and latest_expected_date and latest_expected_date not in new_dates:
            reasons.append(f"homepage lost latest expected edition date: {latest_expected_date}")
        if baseline_is_healthy and len(new_dates) < GAZA_HOME_RECENT_EDITION_MIN:
            reasons.append(
                f"homepage recent-editions list below minimum: {len(new_dates)} < {GAZA_HOME_RECENT_EDITION_MIN}"
            )
        if reasons:
            decision = "blocked"
    else:
        decision = "allowed_by_override"
    return {
        "old_dates": old_dates,
        "new_dates": new_dates,
        "added_dates": added_dates,
        "removed_dates": removed_dates,
        "recent_edition_limit": GAZA_HOME_RECENT_EDITION_LIMIT,
        "recent_edition_minimum": GAZA_HOME_RECENT_EDITION_MIN,
        "latest_expected_date": latest_expected_date,
        "decision": decision,
        "reasons": reasons,
        "ok": decision.startswith("allowed"),
    }


def _html_fragment_text(fragment: str) -> str:
    cleaned = re.sub(r"(?is)<script\b.*?</script>|<style\b.*?</style>", " ", fragment)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def _first_clean_text(payload: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str):
            cleaned = re.sub(r"\s+", " ", value).strip()
            if cleaned:
                return cleaned
    return ""


def _coerce_positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _briefing_title_is_generic(title: str, dispatch: DispatchConfig, edition_date: str) -> bool:
    normalized = re.sub(r"\s+", " ", title).strip().casefold()
    if not normalized:
        return True
    generic = {
        edition_date.casefold(),
        "daily briefing",
        "latest briefing",
        "edition archive",
        dispatch.name.casefold(),
        dispatch.tagline.casefold(),
        f"{dispatch.name} - {edition_date}".casefold(),
        f"{dispatch.name} {edition_date}".casefold(),
        f"{dispatch.tagline} - {edition_date}".casefold(),
    }
    return normalized in generic


def _first_page_heading_or_title(index_path: Path) -> str:
    if not index_path.exists():
        return ""
    try:
        text = index_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    selectors = (
        r"<h1(?:\s[^>]*)?>(.*?)</h1>",
        r"<article\b[^>]*class=['\"][^'\"]*food-line-source-card[^'\"]*['\"][^>]*>.*?<h3\b[^>]*>(.*?)</h3>",
        r"<title(?:\s[^>]*)?>(.*?)</title>",
    )
    for pattern in selectors:
        match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
        if match:
            cleaned = _html_fragment_text(match.group(1))
            if cleaned:
                return cleaned
    return ""


def _curation_rows(edition_dir: Path) -> list[dict[str, Any]]:
    payload = _load_json_file(edition_dir / "curation_manifest.json")
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("stories", "items", "curated_stories"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _gaza_public_listing_rows(edition_dir: Path) -> list[dict[str, Any]]:
    """Fallback only to positively public, currently rendered, paired story copy.

    This does not enrich old aggregate history or grant correction authority.
    Explicit edition-level metadata remains authoritative. Unknown/enveloped
    manifests and ambiguous article markup provide no inferred fallback.
    """
    payload = _load_json_file(edition_dir / "curation_manifest.json")
    if not isinstance(payload, list):
        return []
    try:
        document = (edition_dir / "index.html").read_bytes().decode("utf-8")
    except (OSError, UnicodeError):
        return []
    eligible = [row for row in payload if isinstance(row, dict)
                and row.get("public_rendered") is True
                and row.get("included_in_public_summary") is True
                and row.get("include_decision") == "include"]
    result: list[dict[str, Any]] = []
    from .gaza_historical_correction import _StrictHtmlTreeParser, CorrectionValidationError
    try:
        nodes = _StrictHtmlTreeParser(document).finish()
    except CorrectionValidationError:
        return []
    def within(node, ancestor):
        while node is not None:
            if node is ancestor:
                return True
            node = node.parent
        return False
    for article_node in (node for node in nodes if node.tag == "article"):
        descendants = [node for node in nodes if within(node, article_node)]
        ancestors = []
        node = article_node.parent
        while node is not None:
            ancestors.append(node)
            node = node.parent
        # Refuse unsupported visibility and nested articles rather than infer
        # public copy from hidden content or ambiguous document structure.
        if any(any(key in node.attrs for key in ("hidden", "inert", "aria-hidden", "style"))
               or node.tag in ("script", "style", "template")
               for node in descendants + ancestors):
            continue
        if (any(node.tag == "article" for node in ancestors)
                or sum(node.tag == "article" for node in descendants) != 1):
            continue
        headings = [node for node in descendants if node.tag == "h3"]
        if len(headings) != 1:
            continue
        heading = headings[0]
        title = _html_fragment_text(document[heading.start_tag_end:heading.end_tag_start])
        article = document[article_node.start:article_node.end]
        matches = [row for row in eligible if _first_clean_text(row, ("title",)) == title]
        if len(matches) != 1:
            continue
        row = matches[0]
        summary = _first_clean_text(row, ("summary",))
        if not summary or summary not in _html_fragment_text(article):
            continue
        result.append(row)
    return result


def _sources_count_from_manifest(edition_dir: Path) -> int | None:
    payload = _load_json_file(edition_dir / "sources_manifest.json")
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for key in ("sources", "items", "records"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return len(rows)
    return None


def briefing_presentation_for_edition(site_root: Path, dispatch: DispatchConfig, edition_date: str) -> BriefingPresentation:
    edition_dir = site_root / dispatch.slug / "editions" / edition_date
    manifest = public_edition_manifest(site_root, dispatch.slug, edition_date)
    title = _first_clean_text(
        manifest,
        (
            "public_archive_title",
            "archive_title",
            "headline",
            "lead_headline",
            "title",
            "edition_title",
            "display_title",
        ),
    )
    if _briefing_title_is_generic(title, dispatch, edition_date):
        page_title = _first_page_heading_or_title(edition_dir / "index.html")
        if not _briefing_title_is_generic(page_title, dispatch, edition_date):
            title = page_title
    curation_rows = _curation_rows(edition_dir)
    fallback_rows = (_gaza_public_listing_rows(edition_dir) if dispatch.slug == "gaza"
                     else curation_rows)
    if _briefing_title_is_generic(title, dispatch, edition_date):
        for row in fallback_rows:
            candidate = _first_clean_text(row, ("title", "headline", "source_title"))
            if not _briefing_title_is_generic(candidate, dispatch, edition_date):
                title = candidate
                break
    if _briefing_title_is_generic(title, dispatch, edition_date):
        title = edition_date

    summary = _first_clean_text(
        manifest,
        (
            "public_archive_subtitle",
            "deck",
            "dek",
            "public_summary",
            "summary",
            "description",
            "edition_summary",
        ),
    )
    if not summary:
        summary_rows = fallback_rows
        if dispatch.slug == "gaza":
            # Never pair one story headline with another story description.
            summary_rows = [row for row in fallback_rows
                            if _first_clean_text(row, ("title",)) == title]
        for row in summary_rows:
            summary = _first_clean_text(
                row,
                (
                    "public_summary",
                    "summary",
                    "summary_or_snippet",
                    "pressure_summary",
                    "claim_supported",
                    "description",
                ),
            )
            if summary:
                break

    source_count = None
    for key in ("public_source_count", "qualified_source_count", "source_count", "total_source_count"):
        source_count = _coerce_positive_int(manifest.get(key))
        if source_count is not None:
            break
    if source_count is None:
        source_count = _sources_count_from_manifest(edition_dir)

    story_count = None
    for key in ("public_story_count", "public_signal_count", "qualified_primary_count", "story_count"):
        story_count = _coerce_positive_int(manifest.get(key))
        if story_count is not None:
            break
    if story_count is None and curation_rows:
        story_count = len(
            [
                row
                for row in curation_rows
                if row.get("included_in_public_summary") is not False and row.get("public_rendered") is not False
            ]
        )

    edition_mode = str(manifest.get("edition_mode") or manifest.get("briefing_type") or manifest.get("edition_type") or "").strip().lower()
    is_no_update = edition_mode == "no_current_update" or (
        dispatch.slug == "food-line"
        and story_count == 0
        and str(manifest.get("source_freshness_status") or "").strip()
    )
    adequacy_status = str(manifest.get("source_adequacy_status") or "").strip().lower()
    adequacy_label = str(manifest.get("source_adequacy_label") or "").strip()
    if edition_mode == "historical_retrospective":
        type_label = "Historical catch-up"
    elif adequacy_status == "limited_source_update" or adequacy_label == "Limited-source update":
        type_label = "Limited-source update"
    elif manifest.get("publication_state") == "private_correction_preview":
        type_label = "Correction"
    else:
        type_label = "Daily briefing"
    if is_no_update:
        type_label = "No qualifying update"
    return BriefingPresentation(
        date=edition_date,
        href=f"editions/{edition_date}/",
        title=title,
        summary=summary,
        source_count=source_count,
        story_count=story_count,
        type_label=type_label,
        is_no_update=is_no_update,
    )


def _count_label(row: BriefingPresentation) -> str:
    if row.source_count is not None:
        return f"{row.source_count} {'source' if row.source_count == 1 else 'sources'}"
    if row.story_count is not None:
        return f"{row.story_count} {'story' if row.story_count == 1 else 'stories'}"
    return ""


def public_edition_label(site_root: Path, dispatch: DispatchConfig, edition_date: str) -> str:
    if dispatch.slug != "cascadia":
        if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
            manifest = public_edition_manifest(site_root, dispatch.slug, edition_date)
            return str(
                manifest.get("public_archive_title")
                or manifest.get("public_summary")
                or edition_date
            ).strip()
        if dispatch.slug in {"gaza", "food-line"}:
            return briefing_presentation_for_edition(site_root, dispatch, edition_date).title
        return edition_date
    manifest = public_edition_manifest(site_root, dispatch.slug, edition_date)
    if manifest.get("coverage_label"):
        return f"{dispatch.name} - {manifest['coverage_label']}"
    if manifest.get("coverage_start") and manifest.get("coverage_end"):
        return f"{dispatch.name} - {format_coverage_label(str(manifest['coverage_start']), str(manifest['coverage_end']))}"
    return edition_date


def public_edition_subtitle(site_root: Path, dispatch: DispatchConfig, edition_date: str) -> str:
    if dispatch.slug != "cascadia":
        if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
            manifest = public_edition_manifest(site_root, dispatch.slug, edition_date)
            return str(manifest.get("public_archive_subtitle") or manifest.get("public_summary") or "").strip()
        if dispatch.slug not in {"gaza", "food-line"}:
            return ""
        row = briefing_presentation_for_edition(site_root, dispatch, edition_date)
        parts = [row.summary]
        count = _count_label(row)
        if count:
            parts.append(count)
        return " | ".join(part for part in parts if part)
    manifest = public_edition_manifest(site_root, dispatch.slug, edition_date)
    if manifest.get("public_story_count") == 0:
        if manifest.get("minimum_review_threshold_met") is True or manifest.get("zero_story_review_status") == "credible":
            return CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE_IDENTIFIED
        return CASCADIA_ZERO_STORY_PUBLIC_SUBTITLE_SURFACED
    subtitle = str(manifest.get("public_archive_subtitle") or "").strip()
    if subtitle:
        return subtitle
    parts = []
    if isinstance(manifest.get("public_story_count"), int):
        count = int(manifest["public_story_count"])
        parts.append(f"{count} {'story' if count == 1 else 'stories'}")
    states = [str(item) for item in manifest.get("public_state_hints") or [] if item]
    categories = [str(item) for item in manifest.get("public_categories") or [] if item]
    if states:
        parts.append(", ".join(states))
    if categories:
        parts.append(", ".join(categories[:4]))
    return " | ".join(parts)


def render_edition_list_item(site_root: Path, dispatch: DispatchConfig, date: str) -> str:
    if dispatch.slug in {"gaza", "food-line"}:
        return render_briefing_list_item(briefing_presentation_for_edition(site_root, dispatch, date))
    label = public_edition_label(site_root, dispatch, date)
    subtitle = public_edition_subtitle(site_root, dispatch, date)
    subtitle_html = f'<br><small>{html.escape(subtitle)}</small>' if subtitle else ""
    actions = ""
    if dispatch.slug == "cascadia":
        map_path = site_root / "cascadia" / "editions" / date / "map.html"
        actions = ' <span class="edition-actions"><a href="editions/{0}/">Read briefing</a>'.format(date)
        if map_path.exists():
            actions += ' | <a href="editions/{0}/map.html">View map</a>'.format(date)
        actions += "</span>"
    if label == date and not actions:
        return f'      <li><a class="edition-date" href="editions/{date}/">{html.escape(date)}</a>{subtitle_html}</li>'
    return (
        f'      <li><span class="edition-date">{html.escape(date)}</span> '
        f'<a href="editions/{date}/">{html.escape(label)}</a>{actions}{subtitle_html}</li>'
    )


def render_briefing_list_item(row: BriefingPresentation) -> str:
    if row.is_no_update:
        count = _count_label(row)
        count_html = f'<span class="archive-row-note">{html.escape(count)} checked</span>' if count else ""
        return (
            f'      <li class="briefing-row briefing-row--no-update"><span class="edition-date">{html.escape(row.date)}</span>'
            f'<span class="no-update-label">No qualifying update</span>{count_html}</li>'
        )
    count = _count_label(row)
    title = row.title if row.title != row.date else row.type_label
    summary_html = f'<span class="briefing-row-summary">{html.escape(row.summary)}</span>' if row.summary else ""
    meta = " | ".join(part for part in (row.type_label, count) if part)
    meta_html = f'<span class="briefing-row-meta">{html.escape(meta)}</span>' if meta else ""
    return (
        f'      <li class="briefing-row briefing-row--readable"><span class="edition-date">{html.escape(row.date)}</span>'
        f'<span class="briefing-row-main"><a class="briefing-row-title" href="{html.escape(row.href)}">{html.escape(title)}</a>'
        f'{summary_html}{meta_html}</span>'
        f'<a class="briefing-row-cta" href="{html.escape(row.href)}">Read briefing</a></li>'
    )


def render_briefing_archive_row(row: BriefingPresentation) -> str:
    if row.is_no_update:
        count = _count_label(row)
        count_html = f'<span class="archive-row-note">{html.escape(count)} checked</span>' if count else ""
        return (
            f'      <li class="archive-row archive-row--no-update"><span class="edition-date">{html.escape(row.date)}</span>'
            f'<span class="no-update-label">No qualifying update</span>{count_html}</li>'
        )
    count = _count_label(row)
    title = row.title if row.title != row.date else row.type_label
    summary_bits = [row.summary, count, row.type_label]
    summary = " | ".join(bit for bit in summary_bits if bit)
    summary_html = f'<span class="archive-row-note">{html.escape(summary)}</span>' if summary else ""
    return (
        f'      <li class="archive-row archive-row--daily"><span class="edition-date">{html.escape(row.date)}</span>'
        f'<span class="briefing-row-main"><a class="briefing-row-title" href="{html.escape(row.href)}">{html.escape(title)}</a>'
        f'{summary_html}</span><a class="briefing-row-cta" href="{html.escape(row.href)}">Read</a></li>'
    )


def render_gaza_historical_catchup_list_item(entry: GazaHistoricalCatchupEntry) -> str:
    description_html = f'<span class="briefing-row-summary">{html.escape(entry.description)}</span>' if entry.description else ""
    return (
        f'      <li class="briefing-row briefing-row--catchup historical-catchup"><span class="edition-date">{html.escape(entry.publication_date)}</span>'
        f'<span class="briefing-row-main"><a class="briefing-row-title" href="catchups/{html.escape(entry.catchup_id)}/">{html.escape(entry.title)}</a>'
        f'{description_html}<span class="briefing-row-meta">Historical catch-up</span></span>'
        f'<a class="briefing-row-cta" href="catchups/{html.escape(entry.catchup_id)}/">Read catch-up</a></li>'
    )


def discover_gaza_no_update_entries(site_root: Path) -> list[GazaNoUpdateEntry]:
    status_root = site_root / "gaza" / "status" / "no-updates"
    if not status_root.exists():
        return []
    entries: dict[str, GazaNoUpdateEntry] = {}
    for path in sorted(status_root.glob("*.json")):
        date = path.stem
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        payload = _load_json_file(path)
        if not isinstance(payload, dict):
            continue
        if payload.get("date") != date:
            continue
        if payload.get("classification") != GAZA_NO_UPDATE_CLASSIFICATION:
            continue
        if payload.get("public_story_count") not in (0, "0"):
            continue
        if payload.get("run_completed_successfully") is not True:
            continue
        message = str(payload.get("message") or GAZA_NO_UPDATE_MESSAGE).strip()
        run_manifest_path = str(payload.get("run_manifest_path") or "").strip()
        collection_report_path = str(payload.get("collection_report_path") or "").strip()
        if not message or not run_manifest_path or not collection_report_path:
            continue
        source_count_value = payload.get("source_count")
        try:
            source_count = int(source_count_value) if source_count_value is not None else None
        except (TypeError, ValueError):
            source_count = None
        entries[date] = GazaNoUpdateEntry(
            date=date,
            message=message,
            source_count=source_count,
            classification=GAZA_NO_UPDATE_CLASSIFICATION,
            run_manifest_path=run_manifest_path,
            collection_report_path=collection_report_path,
        )
    return [entries[date] for date in sorted(entries, reverse=True)]


def render_gaza_no_update_list_item(entry: GazaNoUpdateEntry) -> str:
    source_note = (
        f' <span class="edition-subtitle">{entry.source_count} source records checked.</span>'
        if entry.source_count is not None
        else ""
    )
    return (
        f'      <li class="no-update"><span class="edition-date">{html.escape(entry.date)}</span> '
        f'<span class="no-update-label">No qualifying update</span> '
        f'<span>{html.escape(entry.message)}</span>{source_note}</li>'
    )


def render_gaza_no_update_check_list_item(entry: GazaNoUpdateEntry) -> str:
    source_note = (
        f'<span class="archive-row-note">{entry.source_count} sources checked</span>'
        if entry.source_count is not None
        else ""
    )
    return (
        f'      <li class="no-update-check"><span class="edition-date">{html.escape(entry.date)}</span>'
        f'<span class="no-update-label">No qualifying update</span>{source_note}</li>'
    )


def render_gaza_no_update_check_status_summary(entry: GazaNoUpdateEntry) -> str:
    display_date = _display_date(entry.date)
    return (
        f'      <li class="no-update-check-summary">{html.escape(display_date)} '
        f'\u2014 {html.escape(entry.message)}</li>'
    )


def _gaza_history_row_date(
    row: tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry],
) -> str:
    kind, value = row
    if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry):
        return value.publication_date
    if kind == "no-update" and isinstance(value, GazaNoUpdateEntry):
        return value.date
    return str(value)


def _gaza_history_row_sort_key(
    row: tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry],
) -> tuple[str, int, str, str]:
    kind, value = row
    return (
        _gaza_history_row_date(row),
        1 if kind == "catchup" else 0,
        value.published_at if isinstance(value, GazaHistoricalCatchupEntry) else "",
        value.catchup_id if isinstance(value, GazaHistoricalCatchupEntry) else "",
    )


def _gaza_public_history_rows(
    edition_dates: list[str],
    catchups: list[GazaHistoricalCatchupEntry],
) -> list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]]:
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry]] = [("daily", date) for date in dict.fromkeys(edition_dates)]
    rows.extend(("catchup", entry) for entry in {entry.catchup_id: entry for entry in catchups}.values())
    return sorted(rows, key=_gaza_history_row_sort_key, reverse=True)


def _gaza_public_history_rows_with_no_updates(
    site_root: Path,
    edition_dates: list[str],
    catchups: list[GazaHistoricalCatchupEntry],
    *,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]]:
    edition_dates = [
        date
        for date in edition_dates
        if not _gaza_no_update_supersedes_edition(
            site_root,
            date,
            pages_repo=pages_repo,
            gaza_publication_dates=gaza_publication_dates,
        )
    ]
    rows = _gaza_public_history_rows(edition_dates, catchups)
    no_updates_by_date = {entry.date: entry for entry in discover_gaza_no_update_entries(site_root)}
    existing_dates = {str(date) for date in edition_dates}
    rows.extend(("no-update", entry) for date, entry in no_updates_by_date.items() if date not in existing_dates)
    return sorted(rows, key=_gaza_history_row_sort_key, reverse=True)


def _gaza_month_heading(date_text: str) -> str:
    try:
        return datetime.strptime(date_text, "%Y-%m-%d").strftime("%B %Y")
    except ValueError:
        return date_text


def _render_gaza_archive_daily_row(site_root: Path, dispatch: DispatchConfig, date: str) -> str:
    return render_briefing_archive_row(briefing_presentation_for_edition(site_root, dispatch, date))


def _render_gaza_archive_catchup_row(entry: GazaHistoricalCatchupEntry) -> str:
    detail_parts = [entry.description, "Historical catch-up"]
    detail = " | ".join(part for part in detail_parts if part)
    detail_html = f'<span class="archive-row-note">{html.escape(detail)}</span>' if detail else ""
    return (
        f'      <li class="archive-row archive-row--catchup"><span class="edition-date">{html.escape(entry.publication_date)}</span>'
        f'<span class="briefing-row-main"><a class="briefing-row-title" href="catchups/{html.escape(entry.catchup_id)}/">{html.escape(entry.title)}</a>'
        f'{detail_html}</span><a class="briefing-row-cta" href="catchups/{html.escape(entry.catchup_id)}/">Read</a></li>'
    )


def _render_gaza_archive_no_update_row(entry: GazaNoUpdateEntry) -> str:
    source_note = (
        f'<span class="archive-row-note">{entry.source_count} sources checked</span>'
        if entry.source_count is not None
        else ""
    )
    return (
        f'      <li class="archive-row archive-row--no-update"><span class="edition-date">{html.escape(entry.date)}</span>'
        f'<span class="no-update-label">No qualifying update</span>{source_note}</li>'
        '<li class="no-update" hidden>No qualifying update</li>'
    )


def _render_gaza_archive_row(
    site_root: Path,
    dispatch: DispatchConfig,
    row: tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry],
) -> str:
    kind, value = row
    if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry):
        return _render_gaza_archive_catchup_row(value)
    if kind == "no-update" and isinstance(value, GazaNoUpdateEntry):
        return _render_gaza_archive_no_update_row(value)
    return _render_gaza_archive_daily_row(site_root, dispatch, str(value))


def _compact_gaza_archive_latest_detail(detail: str, *, limit: int = 220) -> str:
    compact = re.sub(r"\s+", " ", detail).strip()
    if len(compact) <= limit:
        return compact
    trimmed = compact[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{trimmed}..."


def _render_gaza_archive_latest_entry(
    site_root: Path,
    dispatch: DispatchConfig,
    row: tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry],
) -> str:
    kind, value = row
    date = _gaza_history_row_date(row)
    if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry):
        title = value.title
        detail = value.description or "Historical catch-up"
        link = f'<a class="button" href="catchups/{html.escape(value.catchup_id)}/">Read catch-up</a>'
    elif kind == "no-update" and isinstance(value, GazaNoUpdateEntry):
        title = "No qualifying update"
        detail = f"{value.source_count} sources checked" if value.source_count is not None else value.message
        link = ""
    else:
        presentation = briefing_presentation_for_edition(site_root, dispatch, date)
        title = presentation.title if presentation.title != date else "Daily briefing"
        detail_parts = [presentation.summary, _count_label(presentation), presentation.type_label]
        detail = _compact_gaza_archive_latest_detail(" | ".join(part for part in detail_parts if part) or "Daily Gaza briefing")
        link = f'<a class="button" href="editions/{html.escape(date)}/">Read latest</a>'
    return (
        '    <section class="archive-latest" aria-label="Latest archive entry">\n'
        '      <p class="eyebrow">Latest entry</p>\n'
        f'      <p class="archive-latest-date">{html.escape(date)}</p>\n'
        f'      <h2>{html.escape(title)}</h2>\n'
        f'      <p>{html.escape(detail)}</p>\n'
        f"      {link}\n"
        "    </section>"
    )


def _gaza_latest_readable_archive_row(
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
) -> tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry] | None:
    for row in rows:
        kind, _ = row
        if kind in {"daily", "catchup"}:
            return row
    return None


def _gaza_readable_history_rows(
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
) -> list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]]:
    return [row for row in rows if row[0] in {"daily", "catchup"}]


def _gaza_no_update_history_rows(
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
) -> list[GazaNoUpdateEntry]:
    return [value for kind, value in rows if kind == "no-update" and isinstance(value, GazaNoUpdateEntry)]


def _render_gaza_readable_history_list(
    site_root: Path,
    dispatch: DispatchConfig,
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
    *,
    limit: int | None = None,
) -> str:
    readable_rows = _gaza_readable_history_rows(rows)
    if limit is not None:
        limited_rows = readable_rows[:limit]
        limited_ids = {
            value.catchup_id if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry) else f"{kind}:{value}"
            for kind, value in limited_rows
        }
        overflow_catchups = [
            row
            for row in readable_rows[limit:]
            if row[0] == "catchup"
            and isinstance(row[1], GazaHistoricalCatchupEntry)
            and row[1].catchup_id not in limited_ids
        ]
        readable_rows = [*limited_rows, *overflow_catchups]
    return "\n".join(
        render_gaza_historical_catchup_list_item(value)
        if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry)
        else render_edition_list_item(site_root, dispatch, str(value))
        for kind, value in readable_rows
    )


def _render_gaza_recent_checks_list(
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
    *,
    limit: int | None = None,
    since_date: str | None = None,
) -> str:
    checks = _gaza_no_update_history_rows(rows)
    if limit is not None:
        checks = checks[:limit]
    rendered: list[str] = []
    for entry in checks:
        rendered.append(render_gaza_no_update_check_list_item(entry))
        if not since_date or entry.date >= since_date:
            rendered.append(render_gaza_no_update_check_status_summary(entry))
    return "\n".join(rendered)


def _gaza_landing_latest_card(
    site_root: Path,
    dispatch: DispatchConfig,
    row: tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry] | None,
) -> str:
    if row is None:
        return (
            '    <article class="gaza-latest-card">\n'
            '      <p class="edition-meta">No readable Gaza briefing is currently listed.</p>\n'
            "    </article>"
        )
    kind, value = row
    date = _gaza_history_row_date(row)
    if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry):
        title = value.title or "Recovered Gaza developments"
        type_label = "Historical catch-up"
        detail = value.description
        href = f"catchups/{html.escape(value.catchup_id)}/"
        cta = "Read catch-up"
        legacy_latest_link = ""
    else:
        presentation = briefing_presentation_for_edition(site_root, dispatch, date)
        title = presentation.title
        if title == date:
            title = presentation.type_label
        type_label = presentation.type_label
        detail_parts = [presentation.summary, _count_label(presentation)]
        detail = " | ".join(part for part in detail_parts if part)
        href = f"editions/{html.escape(date)}/"
        cta = "Read briefing"
        legacy_latest_link = f'      <span hidden><a href="{href}">Read the latest briefing</a></span>\n'
    detail_html = f"      <p>{html.escape(detail)}</p>\n" if detail else ""
    return (
        '    <article class="gaza-latest-card">\n'
        f'      <p class="edition-date">{html.escape(date)}</p>\n'
        f"      <h3>{html.escape(title)}</h3>\n"
        f"{detail_html}"
        f'      <p class="topic-badge topic-badge--gaza">{html.escape(type_label)}</p>\n'
        f'      <p><a class="button" href="{href}">{html.escape(cta)}</a></p>\n'
        f"{legacy_latest_link}"
        "    </article>"
    )


def _gaza_page_aggregate_text(pages_repo: Path, filename: str) -> str | None:
    path = pages_repo / "gaza" / filename
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None


def _gaza_pages_aggregate_baseline(pages_repo: Path) -> dict[str, str] | None:
    """Read a complete Pages aggregate baseline or identify an empty bootstrap.

    A Pages repository with an established Gaza aggregate surface is authoritative.
    Falling back to manifest regeneration when one of its three aggregate files is
    missing or unreadable can silently erase correction, no-update, or other
    historical records, so that state fails closed.  The only permitted fallback is
    an explicitly empty bootstrap: an existing Pages checkout with no Gaza directory
    or with an empty Gaza directory.
    """
    if not pages_repo.exists() or not pages_repo.is_dir():
        raise ValueError("authoritative Gaza aggregate baseline unavailable: Pages repository is missing or not a directory")
    gaza_root = pages_repo / "gaza"
    if not gaza_root.exists():
        return None
    if not gaza_root.is_dir():
        raise ValueError("authoritative Gaza aggregate baseline incomplete/unreadable: Pages gaza path is not a directory")
    paths = {filename: gaza_root / filename for filename in ("archive.html", "index.html", "rss.xml")}
    existing = [path for path in paths.values() if path.exists()]
    if not existing:
        if any(gaza_root.iterdir()):
            raise ValueError(
                "authoritative Gaza aggregate baseline incomplete/unreadable: "
                "Gaza history exists but archive.html, index.html, and rss.xml are absent"
            )
        return None
    if len(existing) != len(paths) or any(not path.is_file() for path in paths.values()):
        raise ValueError("authoritative Gaza aggregate baseline incomplete/unreadable: all archive.html, index.html, and rss.xml files are required")
    baseline: dict[str, str] = {}
    for filename, path in paths.items():
        try:
            # Public history is a byte record: universal-newline reads erase
            # CRLF inside historical RSS items before preservation can check it.
            content = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ValueError(
                f"authoritative Gaza aggregate baseline incomplete/unreadable: cannot read {filename}"
            ) from exc
        if not content:
            raise ValueError(
                f"authoritative Gaza aggregate baseline incomplete/unreadable: {filename} is empty"
            )
        baseline[filename] = content
    return baseline


def _gaza_history_dates_in_text(text: str) -> list[str]:
    """Return relevant dated identities from one aggregate row/item or document."""
    dates: list[str] = []

    def add(value: str) -> None:
        if value not in dates:
            dates.append(value)

    def add_iso_values(value: str) -> None:
        for date in re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", value):
            try:
                datetime.strptime(date, "%Y-%m-%d")
            except ValueError:
                continue
            add(date)

    # Feed timestamps are the identity for correction records whose link points
    # at an older edition. Prefer them over the linked edition date for ordering.
    timestamp_matches = re.findall(
        r"<(?:pubDate|dc:date|date)\b[^>]*>(.*?)</(?:pubDate|dc:date|date)>"
        r"|<time\b[^>]*\bdatetime=[\"']([^\"']+)[\"'][^>]*>",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for iso_value, rfc_value in timestamp_matches:
        value = iso_value or rfc_value
        add_iso_values(value)
        if not re.search(r"\b\d{4}-\d{2}-\d{2}\b", value):
            try:
                parsed = parsedate_to_datetime(value.strip())
            except (TypeError, ValueError, OverflowError):
                parsed = None
            if parsed is not None:
                add(parsed.date().isoformat())
    # Edition links and explicit edition-date spans cover ordinary published rows
    # and no-update records. Generic ISO dates are the final bounded fallback for
    # correction/history fixtures that do not use either markup convention.
    for date in GAZA_PUBLIC_HISTORY_DATE_RE.findall(text):
        add(date)
    add_iso_values(text)
    return dates


def _gaza_daily_identity_dates_in_text(text: str) -> list[str]:
    """Exclude distinct catch-up routes from daily-edition identity only.

    Catch-up publication dates still order retained public history, but are not
    evidence that the daily /editions/YYYY-MM-DD/ route already exists. Strip
    only complete list/feed records whose every link identifies one catch-up
    route. Ambiguous, mixed-route, correction and no-update records retain the
    existing conservative date scan. Never modify the published baseline.
    """
    catchup_route = re.compile(
        rf"(?:{re.escape(BASE_URL)}/gaza/|/gaza/|)catchups/([a-zA-Z0-9_-]+)/?"
    )

    def retain_unless_catchup(match: re.Match[str]) -> str:
        record = match.group(0)
        links = re.findall(r'\bhref=[\"\']([^\"\']+)[\"\']', record, re.IGNORECASE)
        links.extend(re.findall(r'<(?:link|guid)\b[^>]*>([^<]+)</(?:link|guid)>', record, re.IGNORECASE))
        routes = [catchup_route.fullmatch(html.unescape(link).strip()) for link in links]
        if routes and all(routes) and len({route.group(1) for route in routes if route}) == 1:
            return ""
        return record

    daily_text = re.sub(
        r'<(?P<record_tag>li|item)\b[^>]*>.*?</(?P=record_tag)>',
        retain_unless_catchup, text, flags=re.IGNORECASE | re.DOTALL,
    )
    return _gaza_history_dates_in_text(daily_text)


def _gaza_history_date_for_entry(text: str) -> str | None:
    dates = _gaza_history_dates_in_text(text)
    return dates[0] if dates else None


def _gaza_aggregate_latest_date(*values: str) -> str | None:
    dates = [date for value in values for date in _gaza_history_dates_in_text(value)]
    return max(dates) if dates else None


def _gaza_archive_payload_without_layout_metadata(document: str) -> str:
    """Normalize only filter attributes added by the Gaza archive layout."""
    document = re.sub(r" archive-record archive-record--(?:briefing|correction|monitoring)", "", document)
    return re.sub(r' data-record-type="[^"]+" data-month="[^"]+"', "", document)


def _gaza_insert_date_ordered_list_item(
    document: str,
    list_open: str,
    new_row: str,
    edition_date: str,
) -> str:
    list_start = document.index(list_open) + len(list_open)
    list_end = document.index("</ul>", list_start)
    row_matches = list(re.finditer(r"<li\b.*?</li>", document[list_start:list_end], re.DOTALL | re.IGNORECASE))
    insert_at = list_end
    row_indent = ""
    for match in row_matches:
        row_date = _gaza_history_date_for_entry(match.group(0))
        if row_date and row_date < edition_date:
            insert_at = list_start + match.start()
            break
    line_start = document.rfind("\n", list_start, insert_at) + 1
    indent_match = re.match(r"[ \t]*", document[line_start:insert_at])
    if indent_match:
        row_indent = indent_match.group(0)
    prefix = document[:insert_at].rstrip(" \t")
    if not prefix.endswith("\n"):
        prefix += "\n"
    clean_row = new_row.rstrip(" \t\r\n")
    return prefix + row_indent + clean_row + "\n" + row_indent + document[insert_at:]


def _gaza_insert_date_ordered_rss_item(rss: str, new_item: str, edition_date: str) -> str:
    item_matches = list(re.finditer(r"<item\b.*?</item>", rss, re.DOTALL | re.IGNORECASE))
    insert_at = len(rss)
    for match in item_matches:
        item_date = _gaza_history_date_for_entry(match.group(0))
        if item_date and item_date < edition_date:
            insert_at = match.start()
            break
    if insert_at == len(rss):
        channel_close = rss.find("</channel>")
        if channel_close >= 0:
            insert_at = channel_close
    line_start = rss.rfind("\n", 0, insert_at) + 1
    indent_match = re.match(r"[ \t]*", rss[line_start:insert_at])
    item_indent = indent_match.group(0) if indent_match else ""
    prefix = rss[:insert_at].rstrip(" \t")
    if not prefix.endswith("\n"):
        prefix += "\n"
    clean_item = new_item.rstrip(" \t\r\n")
    return prefix + item_indent + clean_item + "\n" + item_indent + rss[insert_at:]


def _gaza_month_key(heading: str) -> tuple[int, int] | None:
    try:
        parsed = datetime.strptime(heading.strip(), "%B %Y")
    except ValueError:
        return None
    return parsed.year, parsed.month


def _gaza_insert_missing_archive_month(archive: str, month_section: str, month_heading: str) -> str:
    month_pattern = re.compile(
        r'[ \t]*<section class="archive-month"><h2>(?P<heading>[^<]+)</h2>\r?\n'
        r'[ \t]*<ul class="edition-list archive-list">.*?\r?\n[ \t]*</ul>\r?\n[ \t]*</section>',
        re.DOTALL,
    )
    month_matches = list(month_pattern.finditer(archive))
    new_key = _gaza_month_key(month_heading)
    if new_key is None:
        raise ValueError(f"Gaza archive cannot order unknown month heading: {month_heading}")
    insert_at = archive.rfind("</body>")
    if insert_at < 0:
        raise ValueError("Gaza archive baseline has no month section or body close")
    for match in month_matches:
        existing_key = _gaza_month_key(match.group("heading"))
        if existing_key is None:
            raise ValueError(f"Gaza archive cannot order unknown month heading: {match.group('heading')}")
        if existing_key < new_key:
            insert_at = match.start()
            break
    prefix = archive[:insert_at]
    if prefix and not prefix.endswith("\n"):
        prefix += "\n"
    return prefix + month_section + "\n" + archive[insert_at:]


def _gaza_render_new_rss_item(site_root: Path, dispatch: DispatchConfig, edition_date: str) -> str:
    presentation = briefing_presentation_for_edition(site_root, dispatch, edition_date)
    label = public_edition_label(site_root, dispatch, edition_date)
    if label == edition_date:
        label = presentation.type_label
    detail_parts = [presentation.summary, _count_label(presentation), presentation.type_label]
    detail = " | ".join(part for part in detail_parts if part)
    edition_url = f"{BASE_URL}/{dispatch.slug}/editions/{edition_date}/"
    return f"""  <item>
    <title>{html.escape(dispatch.name)} - {html.escape(label)}</title>
    <link>{edition_url}</link>
    <guid>{edition_url}</guid>
    <description>{html.escape(detail)}</description>
  </item>"""


def _gaza_aggregate_render_from_pages_history(
    site_root: Path,
    dispatch: DispatchConfig,
    edition_date: str,
    pages_repo: Path,
    *,
    dry_run: bool,
    wrote: list[str],
) -> bool:
    """Preserve authoritative Gaza aggregate history and add only a new edition.

    Pages is the immutable public-history baseline. Rebuilding aggregate rows from
    every historical manifest can change old titles, summaries, correction rows,
    and no-update notices even when only one new edition is intended. This helper
    carries the baseline bytes forward and inserts the current edition once.
    """
    from .gaza_public_history_reconciliation import aggregate_history_proof
    correction_proof = aggregate_history_proof(pages_repo, site_root, edition_date)
    baseline = _gaza_pages_aggregate_baseline(pages_repo)
    if baseline is None:
        return False
    archive = baseline["archive.html"]
    index = baseline["index.html"]
    rss = baseline["rss.xml"]
    from .gaza_public_history_reconciliation import former_latest_record
    displaced_latest = former_latest_record(index) if correction_proof is not None else None

    baseline_date_sets = {
        "archive": set(_gaza_daily_identity_dates_in_text(archive)),
        "index": set(_gaza_daily_identity_dates_in_text(index)),
        "rss": set(_gaza_daily_identity_dates_in_text(rss)),
    }
    present = {name for name, dates in baseline_date_sets.items() if edition_date in dates}
    if present and present != set(baseline_date_sets):
        raise ValueError(
            f"Gaza aggregate history has partial current-date identity for {edition_date}: {sorted(present)}"
        )

    if present == set(baseline_date_sets):
        expected_payloads = {
            "archive.html": render_briefing_archive_row(briefing_presentation_for_edition(site_root, dispatch, edition_date)),
            "index.html": render_briefing_list_item(briefing_presentation_for_edition(site_root, dispatch, edition_date)),
            "rss.xml": _gaza_render_new_rss_item(site_root, dispatch, edition_date),
        }
        comparison_baseline = dict(baseline)
        comparison_baseline["archive.html"] = _gaza_archive_payload_without_layout_metadata(
            comparison_baseline["archive.html"]
        )
        mismatched = [
            filename for filename, payload in expected_payloads.items() if payload not in comparison_baseline[filename]
        ]
        if mismatched:
            raise ValueError(
                f"Gaza aggregate date {edition_date} is already listed with a mismatched payload on {', '.join(mismatched)}; use the separate correction workflow"
            )
        rendered = {"index.html": index, "archive.html": archive, "rss.xml": rss}
    else:
        row = ("daily", edition_date)
        archive_row = _add_record_attributes(
            render_briefing_archive_row(briefing_presentation_for_edition(site_root, dispatch, edition_date))
        )
        # A catch-up publication is a separate route, not the latest daily.
        # Correction/no-update dates remain conservative latest-entry blockers.
        baseline_latest_date = max(
            (date for dates in baseline_date_sets.values() for date in dates),
            default=None,
        )
        is_newest_edition = baseline_latest_date is None or edition_date > baseline_latest_date
        if is_newest_edition:
            archive_latest = _render_gaza_archive_latest_entry(site_root, dispatch, row)
            archive_latest_pattern = re.compile(
                r'[ \t]*<section class="archive-latest" aria-label="Latest archive entry">.*?[ \t]*</section>',
                re.DOTALL,
            )
            archive_matches = archive_latest_pattern.findall(archive)
            if len(archive_matches) != 1:
                raise ValueError("Gaza archive baseline must contain exactly one latest-entry section")
            archive = archive_latest_pattern.sub(archive_latest, archive, count=1)
        month_heading = _gaza_month_heading(edition_date)
        month_open_match = re.search(
            rf'[ \t]*<section class="archive-month"><h2>{re.escape(html.escape(month_heading))}</h2>\r?\n'
            rf'[ \t]*<ul class="edition-list archive-list">',
            archive,
        )
        if month_open_match is None:
            month_section = (
                f'    <section class="archive-month"><h2>{html.escape(month_heading)}</h2>\n'
                '      <ul class="edition-list archive-list">\n'
                f"{archive_row}\n"
                "      </ul>\n    </section>"
            )
            archive = _gaza_insert_missing_archive_month(archive, month_section, month_heading)
        else:
            archive = _gaza_insert_date_ordered_list_item(
                archive,
                month_open_match.group(0),
                archive_row,
                edition_date,
            )

        if is_newest_edition:
            latest_card = _gaza_landing_latest_card(site_root, dispatch, row)
            latest_card_pattern = re.compile(
                r'[ \t]*<article class="gaza-latest-card">.*?[ \t]*</article>',
                re.DOTALL,
            )
            index_matches = latest_card_pattern.findall(index)
            if len(index_matches) != 1:
                raise ValueError("Gaza homepage baseline must contain exactly one latest card")
            index = latest_card_pattern.sub(latest_card, index, count=1)
        readable_open_match = re.search(r'[ \t]*<ul class="edition-list gaza-readable-list">', index)
        if readable_open_match is None:
            raise ValueError("Gaza homepage baseline has no readable-briefings list")
        readable_open = readable_open_match.group(0)
        if displaced_latest is not None and is_newest_edition:
            old_date, _old_card, old_row = displaced_latest
            index = _gaza_insert_date_ordered_list_item(index, readable_open, old_row, old_date)
        readable_row = render_briefing_list_item(briefing_presentation_for_edition(site_root, dispatch, edition_date))
        index = _gaza_insert_date_ordered_list_item(index, readable_open, readable_row, edition_date)

        rss_item = _gaza_render_new_rss_item(site_root, dispatch, edition_date)
        rss_description = re.search(r"  <description>.*?</description>\r?\n", rss, re.DOTALL)
        if rss_description is None:
            raise ValueError("Gaza RSS baseline has no channel description")
        rss = _gaza_insert_date_ordered_rss_item(rss, rss_item, edition_date)
        # Preserve the authoritative archive bytes; only the inserted row gets
        # new layout metadata. Re-layout of the full baseline causes history drift.
        if "</head>" in index and "<body>" in index:
            index = apply_gaza_home_layout(index)
        rendered = {"index.html": index, "archive.html": archive, "rss.xml": rss}

    if correction_proof is not None:
        from .gaza_public_history_reconciliation import assert_aggregate_projections_preserved
        assert_aggregate_projections_preserved(baseline, rendered)
        if aggregate_history_proof(pages_repo, site_root, edition_date) != correction_proof or _gaza_pages_aggregate_baseline(pages_repo) != baseline:
            raise ValueError("verified Gaza public history changed during aggregate rendering")
    for filename, content in rendered.items():
        # Binary writes avoid re-translating retained CRLF to CRCRLF on Windows.
        write_bytes(site_root / "gaza" / filename, content.encode("utf-8"), dry_run, wrote)
    return True


def _gaza_aggregate_preserve_pages_history(
    site_root: Path,
    pages_repo: Path,
    *,
    dry_run: bool,
    wrote: list[str],
    edition_date: str | None = None,
) -> bool:
    """Carry the exact authoritative aggregate bytes through a no-current run."""
    from .gaza_public_history_reconciliation import aggregate_history_proof
    correction_proof = aggregate_history_proof(pages_repo, site_root, edition_date)
    baseline = _gaza_pages_aggregate_baseline(pages_repo)
    if baseline is None:
        return False
    if correction_proof is not None:
        if aggregate_history_proof(pages_repo, site_root, edition_date) != correction_proof or _gaza_pages_aggregate_baseline(pages_repo) != baseline:
            raise ValueError("verified Gaza public history changed during aggregate preservation")
    for filename in ("index.html", "archive.html", "rss.xml"):
        write_bytes(site_root / "gaza" / filename, baseline[filename].encode("utf-8"), dry_run, wrote)
    return True


def _render_gaza_archive_grouped_history(
    site_root: Path,
    dispatch: DispatchConfig,
    rows: list[tuple[str, str | GazaHistoricalCatchupEntry | GazaNoUpdateEntry]],
) -> str:
    if not rows:
        return "<p>No public Gaza archive entries are currently listed.</p>"
    readable_latest = _gaza_latest_readable_archive_row(rows)
    sections: list[str] = []
    if readable_latest is not None:
        sections.append(_render_gaza_archive_latest_entry(site_root, dispatch, readable_latest))
    active_month = ""
    active_items: list[str] = []
    for row in rows:
        month = _gaza_month_heading(_gaza_history_row_date(row))
        if active_month and month != active_month:
            sections.append(
                f'    <section class="archive-month"><h2>{html.escape(active_month)}</h2>\n'
                '      <ul class="edition-list archive-list">\n'
                + "\n".join(active_items)
                + "\n      </ul>\n    </section>"
            )
            active_items = []
        active_month = month
        active_items.append(_render_gaza_archive_row(site_root, dispatch, row))
    if active_month:
        sections.append(
            f'    <section class="archive-month"><h2>{html.escape(active_month)}</h2>\n'
            '      <ul class="edition-list archive-list">\n'
            + "\n".join(active_items)
            + "\n      </ul>\n    </section>"
        )
    return "\n".join(sections)


def _render_gaza_public_history_list(
    site_root: Path,
    dispatch: DispatchConfig,
    edition_dates: list[str],
    catchups: list[GazaHistoricalCatchupEntry],
    *,
    limit: int | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> str:
    rows = _gaza_public_history_rows_with_no_updates(
        site_root,
        edition_dates,
        catchups,
        gaza_publication_dates=gaza_publication_dates,
        pages_repo=pages_repo,
    )
    if limit is not None:
        rows = rows[:limit]
    return "\n".join(
        render_gaza_historical_catchup_list_item(value)
        if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry)
        else render_gaza_no_update_list_item(value)
        if kind == "no-update" and isinstance(value, GazaNoUpdateEntry)
        else render_edition_list_item(site_root, dispatch, str(value))
        for kind, value in rows
    )


def discover_public_edition_dates(
    site_root: Path,
    slug: str,
    max_edition_date: str | None = None,
    pages_repo: Path | None = None,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> list[str]:
    editions_root = site_root / slug / "editions"
    if not editions_root.exists():
        return []
    if slug == "cascadia":
        dated: list[tuple[str, str]] = []
        for path in editions_root.iterdir():
            if not path.is_dir() or len(path.name) != 10:
                continue
            edition_date = path.name
            if max_edition_date and edition_date > max_edition_date:
                continue
            if not public_edition_is_listable(site_root, slug, edition_date):
                continue
            manifest = public_edition_manifest(site_root, slug, edition_date)
            coverage_end = str(manifest.get("coverage_end") or "").strip() or edition_date
            dated.append((edition_date, coverage_end))
        # For Cascadia, sort by weekly coverage_end (newest first), then by edition folder date.
        return [edition_date for edition_date, _ in sorted(dated, key=lambda row: (row[1], row[0]), reverse=True)]
    if slug == "gaza":
        dated: set[str] = set()
        for candidate_root in _gaza_public_edition_dirs(site_root, pages_repo):
            for path in candidate_root.iterdir():
                if path.is_dir() and len(path.name) == 10:
                    dated.add(path.name)
        return sorted(
            (
                edition_date
                for edition_date in dated
                if (not max_edition_date or edition_date <= max_edition_date)
                and _gaza_public_edition_is_listable(
                    site_root,
                    edition_date,
                    pages_repo,
                    gaza_publication_dates=gaza_publication_dates,
                )
            ),
            reverse=True,
        )
    return sorted(
        (
            path.name
            for path in editions_root.iterdir()
            if (
                path.is_dir()
                and len(path.name) == 10
                and (not max_edition_date or path.name <= max_edition_date)
                and public_edition_is_listable(site_root, slug, path.name)
            )
        ),
        reverse=True,
    )


def discover_edition_dirs(root: Path, slug: str) -> list[Path]:
    editions_root = root / slug / "editions"
    if not editions_root.exists():
        return []
    return sorted(
        [
            path
            for path in editions_root.iterdir()
            if path.is_dir() and len(path.name) == 10
        ],
        key=lambda item: item.name,
    )


def _copytree_if_missing(source_dir: Path, target_dir: Path, dry_run: bool, wrote: list[str]) -> bool:
    if target_dir.exists():
        return False
    if dry_run:
        wrote.append(str(target_dir))
        return True
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, target_dir)
    wrote.append(str(target_dir))
    return True


def backfill_public_editions_from_dispatch_output(
    root: Path,
    site_root: Path,
    dry_run: bool,
    wrote: list[str],
    only_dispatches: tuple[str, ...] = (),
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    backfilled: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    eligible_dispatches = list(ONLY_DISPATCH_CHOICES) if not only_dispatches else list(only_dispatches)
    for slug in eligible_dispatches:
        source_dirs = discover_edition_dirs(root / "output" / "dispatches", slug)
        for source_dir in source_dirs:
            edition_date = source_dir.name
            target_dir = site_root / slug / "editions" / edition_date
            if target_dir.exists():
                continue
            index_path = source_dir / "index.html"
            manifest_path = source_dir / "edition_manifest.json"
            sources_path = source_dir / "sources_manifest.json"
            curation_path = source_dir / "curation_manifest.json"
            if not (index_path.exists() and manifest_path.exists() and sources_path.exists() and curation_path.exists()):
                skipped.append(
                    {
                        "dispatch": slug,
                        "edition_date": edition_date,
                        "reason": "missing_required_public_artifacts_in_output_dispatches",
                        "source": str(source_dir),
                    }
                )
                continue
            prose_violations = html_contains_public_prose_violations(index_path.read_text(encoding="utf-8"))
            if prose_violations:
                skipped.append(
                    {
                        "dispatch": slug,
                        "edition_date": edition_date,
                        "reason": "public_prose_quality_violation",
                        "source": str(source_dir),
                    }
                )
                continue
            if not _copytree_if_missing(source_dir, target_dir, dry_run=dry_run, wrote=wrote):
                continue
            if public_edition_is_listable(site_root, slug, edition_date):
                backfilled.append(
                    {
                        "dispatch": slug,
                        "edition_date": edition_date,
                        "source": str(source_dir),
                        "target": str(target_dir),
                    }
                )
                continue
            skipped.append(
                {
                    "dispatch": slug,
                    "edition_date": edition_date,
                    "reason": "non_publishable_or_failed_listability_rules",
                    "source": str(source_dir),
                }
            )
            if not dry_run and target_dir.exists():
                shutil.rmtree(target_dir)
    return backfilled, skipped


def _edition_has_required_public_artifacts(edition_dir: Path) -> bool:
    required = ["index.html", "edition_manifest.json", "sources_manifest.json", "curation_manifest.json"]
    return all((edition_dir / name).exists() for name in required)


def _reconciliation_is_reparse(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def _reconciliation_path_exists(path: Path) -> bool:
    """Detect ordinary and dangling paths without following reparse points."""
    return path.exists() or os.path.lexists(str(path))


def _reconciliation_collision_recovery_supported() -> bool:
    return os.name == "nt"


def _reconciliation_assert_ordinary_path(path: Path) -> None:
    lexical = Path(path)
    probe = lexical
    while True:
        if _reconciliation_is_reparse(probe):
            raise ValueError(f"reparse or symlink ancestor refused during reconciliation: {probe}")
        parent = probe.parent
        if parent == probe:
            break
        probe = parent


def _reconciliation_inventory(root: Path) -> dict[str, tuple[str, int]]:
    """Hash a private reconciliation tree without following reparse points."""
    _reconciliation_assert_ordinary_path(root)
    root = root.resolve()
    if not root.exists():
        return {}
    if _reconciliation_is_reparse(root) or not root.is_dir():
        raise ValueError(f"reconciliation root is not an ordinary directory: {root}")
    result: dict[str, tuple[str, int]] = {}
    for path in sorted(root.rglob("*")):
        if _reconciliation_is_reparse(path):
            raise ValueError(f"reparse or symlink refused during reconciliation: {path}")
        if not path.is_file():
            continue
        result[path.relative_to(root).as_posix()] = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size)
    return result


def _assert_reconciliation_backup_boundary(backup_root: Path, source_root: Path, pages_root: Path) -> Path:
    _reconciliation_assert_ordinary_path(backup_root)
    _reconciliation_assert_ordinary_path(source_root)
    _reconciliation_assert_ordinary_path(pages_root)
    _reconciliation_assert_ordinary_path(Path(backup_root) / "gaza" / "conflicting-corrections")
    backup_root = backup_root.resolve()
    source_root = source_root.resolve()
    pages_root = pages_root.resolve()
    for ancestor in [backup_root, *backup_root.parents]:
        if ancestor.exists() and _reconciliation_is_reparse(ancestor):
            raise ValueError(f"reconciliation backup ancestor is a reparse point: {ancestor}")
    protected_output = source_root / "output" / "site"
    for left, right in ((backup_root, protected_output), (backup_root, pages_root)):
        if left == right or left in right.parents or right in left.parents:
            raise ValueError(f"reconciliation backup overlaps protected root: {backup_root}")
    backup_root.mkdir(parents=True, exist_ok=True)
    if _reconciliation_is_reparse(backup_root) or not backup_root.is_dir():
        raise ValueError(f"reconciliation backup root is not ordinary: {backup_root}")
    return backup_root


def _reconciliation_backup_destination(
    backup_root: Path,
    edition_date: str,
    digest: str,
    before: dict[str, tuple[str, int]],
) -> tuple[Path, bool]:
    """Choose a private backup path and report whether collision recovery is used."""
    backup_parent = backup_root / "gaza" / "conflicting-corrections"
    preserved = backup_parent / f"{edition_date}-{digest[:20]}"
    _reconciliation_assert_ordinary_path(preserved)
    if not _reconciliation_path_exists(preserved):
        return preserved, False

    if not preserved.is_dir() or _reconciliation_inventory(preserved) != before:
        raise ValueError(f"conflicting reconciliation backup collision: {preserved}")

    # An identical inventory is not authority to overwrite or discard anything.
    # Preserve the existing directory and select a collision-free sibling for the
    # target being moved now.  If a sibling exists with different bytes, fail
    # closed rather than treating its name or hash as permission to replace it.
    suffix = 1
    while True:
        candidate = backup_parent / f"{edition_date}-{digest[:20]}-recovery-{suffix}"
        _reconciliation_assert_ordinary_path(candidate)
        if not _reconciliation_path_exists(candidate):
            return candidate, True
        if not candidate.is_dir() or _reconciliation_inventory(candidate) != before:
            raise ValueError(f"conflicting reconciliation backup collision: {candidate}")
        suffix += 1


def _preserve_conflicting_gaza_correction(target_dir: Path, backup_root: Path, edition_date: str) -> Path:
    """Move conflicting generated bytes to a verified private backup."""
    _reconciliation_assert_ordinary_path(target_dir)
    _reconciliation_assert_ordinary_path(backup_root / "gaza" / "conflicting-corrections")
    before = _reconciliation_inventory(target_dir)
    digest = hashlib.sha256(
        "\n".join(f"{name}|{sha}|{size}" for name, (sha, size) in sorted(before.items())).encode("utf-8")
    ).hexdigest()
    preserved, collision_recovery = _reconciliation_backup_destination(backup_root, edition_date, digest, before)
    if collision_recovery and not _reconciliation_collision_recovery_supported():
        raise RuntimeError(
            "collision recovery requires Windows no-clobber rename semantics; "
            f"unsupported platform refused before preservation mutation at {preserved}"
        )
    preserved.parent.mkdir(parents=True, exist_ok=True)
    try:
        # On the Windows runner, os.rename refuses an occupied destination;
        # unlike shutil.move, it cannot move the source inside a directory
        # that appeared after destination selection.
        _reconciliation_assert_ordinary_path(preserved)
        if _reconciliation_path_exists(preserved):
            raise FileExistsError(f"reconciliation backup destination became occupied: {preserved}")
        os.rename(str(target_dir), str(preserved))
    except FileExistsError as exc:
        raise RuntimeError(
            "generated evidence preservation refused an occupied backup destination; "
            f"target remains recoverable at {target_dir}; destination {preserved}: {exc}"
        ) from exc
    except Exception as exc:
        raise RuntimeError(
            "generated evidence preservation move failed for target "
            f"{target_dir}; preserved destination {preserved} may contain a "
            f"partial or complete recoverable backup; state is uncertain: {exc}"
        ) from exc
    if not preserved.exists() or not preserved.is_dir():
        raise RuntimeError(f"generated evidence move completed without an ordinary backup directory at {preserved}")
    try:
        verified = _reconciliation_inventory(preserved)
    except Exception as exc:
        raise RuntimeError(f"generated evidence moved but hash verification failed; recoverable copy at {preserved}: {exc}") from exc
    if target_dir.exists() or verified != before:
        raise RuntimeError(
            f"conflicting reconciliation preservation/hash verification failed for {target_dir}; recoverable copy at {preserved}"
        )
    return preserved


def reconcile_gaza_public_editions(
    root: Path,
    site_root: Path,
    dry_run: bool,
    wrote: list[str],
    pages_repo: Path | None = None,
    backup_root: Path = DEFAULT_BACKUP_ROOT,
    max_public_date: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    # Check the caller-provided lexical roots before any later resolve() call.
    # This keeps a symlink/junction hidden behind a resolved path from entering
    # the reconciliation boundary checks.
    _reconciliation_assert_ordinary_path(root)
    _reconciliation_assert_ordinary_path(site_root)
    if pages_repo is not None:
        _reconciliation_assert_ordinary_path(pages_repo)
    from .gaza_public_history_reconciliation import reconcile_published_profile
    preserved_oct25 = reconcile_published_profile(
        root, site_root, pages_repo, before_date=max_public_date,
        dry_run=dry_run, wrote=wrote, backup_root=backup_root,
    )
    discovered: list[dict[str, str]] = []
    backfilled: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    editions_by_date: dict[str, list[tuple[str, Path]]] = {}

    candidates = [
        ("output_dispatches", root / "output" / "dispatches" / "gaza" / "editions"),
        ("output_site", site_root / "gaza" / "editions"),
    ]
    if pages_repo is not None:
        candidates.append(("pages_repo", pages_repo / "gaza" / "editions"))

    for source_name, base in candidates:
        if not base.exists():
            continue
        for edition_dir in sorted([path for path in base.iterdir() if path.is_dir() and len(path.name) == 10], key=lambda item: item.name):
            date = edition_dir.name
            discovered.append({"edition_date": date, "source": source_name, "path": str(edition_dir)})
            editions_by_date.setdefault(date, []).append((source_name, edition_dir))

    for edition_date in sorted(editions_by_date.keys()):
        if max_public_date and edition_date > max_public_date:
            continue
        target_dir = site_root / "gaza" / "editions" / edition_date
        if preserved_oct25 and edition_date == "2026-10-25":
            # The full immutable profile (including its correction record) was
            # validated/copied above, not regenerated or dropped by listability.
            backfilled.append({"edition_date": edition_date, "source": "fixed_public_history",
                               "source_path": str(pages_repo / "gaza/editions" / edition_date),
                               "target_path": str(target_dir)})
            continue
        authoritative_correction = _gaza_pages_correction_only_edition_dir(pages_repo, edition_date)
        if target_dir.exists():
            if authoritative_correction is not None and not _gaza_edition_dirs_byte_equal(
                target_dir, authoritative_correction
            ):
                if not _edition_has_required_public_artifacts(authoritative_correction):
                    raise ValueError(f"authoritative Gaza correction is incomplete: {authoritative_correction}")
                if dry_run:
                    skipped.append(
                        {
                            "edition_date": edition_date,
                            "reason": "conflicting_local_bytes_requires_private_preservation",
                        }
                    )
                    continue
                backup_root_full = _assert_reconciliation_backup_boundary(backup_root, root, pages_repo or root)
                authority_inventory = _reconciliation_inventory(authoritative_correction)
                preserved = _preserve_conflicting_gaza_correction(target_dir, backup_root_full, edition_date)
                try:
                    target_dir.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(authoritative_correction, target_dir)
                    if not target_dir.exists() or not target_dir.is_dir():
                        raise RuntimeError("copy produced no ordinary target directory")
                    if _reconciliation_inventory(target_dir) != authority_inventory:
                        raise RuntimeError("restored target inventory does not match authority")
                except Exception as exc:
                    raise RuntimeError(
                        "authoritative Gaza correction restoration failed for target "
                        f"{target_dir}; recoverable preserved backup {preserved}: {exc}"
                    ) from exc
                skipped.append(
                    {
                        "edition_date": edition_date,
                        "reason": "conflicting_local_bytes_preserved_and_authoritative_correction_restored",
                        "preserved_path": str(preserved),
                    }
                )
            continue
        chosen: tuple[str, Path] | None = None
        source_order = (
            ("pages_repo", "output_dispatches", "output_site")
            if authoritative_correction is not None
            else ("output_dispatches", "output_site", "pages_repo")
        )
        for source_name in source_order:
            for candidate_source, candidate_dir in editions_by_date[edition_date]:
                if candidate_source != source_name:
                    continue
                if not _edition_has_required_public_artifacts(candidate_dir):
                    continue
                chosen = (candidate_source, candidate_dir)
                break
            if chosen:
                break
        if not chosen:
            skipped.append(
                {
                    "edition_date": edition_date,
                    "reason": "missing_required_public_artifacts",
                }
            )
            continue
        source_name, source_dir = chosen
        _copytree_if_missing(source_dir, target_dir, dry_run=dry_run, wrote=wrote)
        if _gaza_public_edition_is_listable(site_root, edition_date, pages_repo):
            backfilled.append(
                {
                    "edition_date": edition_date,
                    "source": source_name,
                    "source_path": str(source_dir),
                    "target_path": str(target_dir),
                }
            )
        else:
            skipped.append(
                {
                    "edition_date": edition_date,
                    "reason": "non_publishable_or_failed_listability_rules",
                }
            )
            if not dry_run and target_dir.exists():
                shutil.rmtree(target_dir)

    archive_entries = [
        {"edition_date": date}
        for date in discover_public_edition_dates(site_root, "gaza", pages_repo=pages_repo)
    ]
    return {
        "discovered": discovered,
        "backfilled": backfilled,
        "skipped": skipped,
        "archive_entries": archive_entries,
    }


def reconcile_care_line_public_editions_from_pages(
    site_root: Path,
    pages_repo: Path | None,
    *,
    dry_run: bool,
    wrote: list[str],
) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {
        "discovered": [],
        "backfilled": [],
        "skipped": [],
    }
    if pages_repo is None:
        return result
    pages_editions_root = pages_repo / CARE_LINE_DISPATCH_SLUG / "editions"
    if not pages_editions_root.exists():
        return result
    for source_dir in sorted(
        (
            path
            for path in pages_editions_root.iterdir()
            if path.is_dir() and len(path.name) == 10
        ),
        key=lambda path: path.name,
    ):
        edition_date = source_dir.name
        result["discovered"].append(
            {
                "edition_date": edition_date,
                "source": "pages_repo",
                "path": str(source_dir),
            }
        )
        target_dir = site_root / CARE_LINE_DISPATCH_SLUG / "editions" / edition_date
        if target_dir.exists():
            continue
        if not existing_public_edition_files(pages_repo, CARE_LINE_DISPATCH_SLUG, edition_date):
            result["skipped"].append(
                {
                    "edition_date": edition_date,
                    "reason": "missing_required_public_artifacts",
                }
            )
            continue
        if not public_edition_is_listable(pages_repo, CARE_LINE_DISPATCH_SLUG, edition_date):
            result["skipped"].append(
                {
                    "edition_date": edition_date,
                    "reason": "non_publishable_or_failed_listability_rules",
                }
            )
            continue
        copied_paths = [target_dir / path.relative_to(source_dir) for path in source_dir.rglob("*") if path.is_file()]
        wrote.extend(str(path) for path in copied_paths)
        if not dry_run:
            shutil.copytree(source_dir, target_dir)
        result["backfilled"].append(
            {
                "edition_date": edition_date,
                "source": "pages_repo",
                "source_path": str(source_dir),
                "target_path": str(target_dir),
            }
        )
    return result


def _display_date_range_for_week(edition_date: str) -> str:
    end = datetime.strptime(edition_date, "%Y-%m-%d").date()
    start = end - timedelta(days=6)
    return f"{start.strftime('%B')} {start.day}\u2013{end.strftime('%B')} {end.day}, {end.year}"


def _display_date(iso_date: str) -> str:
    try:
        parsed = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        return iso_date
    return f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}"


def _refresh_american_pressure_map_route(site_root: Path, edition_date: str, dry_run: bool, wrote: list[str]) -> None:
    map_dir = site_root / "american-pressure" / "map"
    map_data_path = map_dir / "map_data.json"
    map_html_path = map_dir / "index.html"
    edition_manifest_path = site_root / "american-pressure" / "editions" / edition_date / "edition_manifest.json"
    display_date_range = _display_date_range_for_week(edition_date)
    if edition_manifest_path.exists():
        try:
            manifest = json.loads(edition_manifest_path.read_text(encoding="utf-8"))
            display_date_range = str(manifest.get("display_date_range") or display_date_range)
        except json.JSONDecodeError:
            pass
    payload: dict[str, Any] = {
        "edition_date": edition_date,
        "display_date_range": display_date_range,
    }
    if map_data_path.exists():
        try:
            loaded = json.loads(map_data_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                payload = loaded
        except json.JSONDecodeError:
            pass
    payload["edition_date"] = edition_date
    payload["display_date_range"] = display_date_range
    write_text(map_data_path, json.dumps(payload, indent=2), dry_run, wrote)

    fallback_map_html = (
        f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>American Pressure Map</title><link rel="stylesheet" href="../assets/site.css"></head><body>'
        f'<main class="home ap-map-home"><header class="ap-map-top"><p class="eyebrow">American Pressure Map</p>'
        f'<h1>American Pressure Map</h1><p class="ap-map-subtitle">Source-backed signs of household or community strain across the U.S. ({html.escape(display_date_range)}).</p>'
        f'<p class="ap-map-links"><a href="/american-pressure/">Dispatch</a> | <a href="/american-pressure/archive.html">Archive</a> | <a href="/">Home</a></p>'
        f'</header></main></body></html>'
    )
    html_text = map_html_path.read_text(encoding="utf-8") if map_html_path.exists() else fallback_map_html
    updated = re.sub(
        r'(<p class="ap-map-subtitle">Source-backed signs of household or community strain across the U\.S\. \().*?(\)\.</p>)',
        rf"\g<1>{display_date_range}\g<2>",
        html_text,
        count=1,
    )
    updated = re.sub(
        r'<p class="ap-map-links">.*?</p>',
        '<p class="ap-map-links"><a href="/american-pressure/">Dispatch</a> | <a href="/american-pressure/archive.html">Archive</a> | <a href="/">Home</a></p>',
        updated,
        count=1,
        flags=re.DOTALL,
    )
    write_text(map_html_path, updated, dry_run, wrote)


def remove_unlistable_public_cascadia_editions(site_root: Path, dry_run: bool, wrote: list[str]) -> list[str]:
    editions_root = site_root / "cascadia" / "editions"
    if not editions_root.exists():
        return []
    removed: list[str] = []
    for edition_dir in sorted(editions_root.iterdir()):
        if not edition_dir.is_dir() or len(edition_dir.name) != 10:
            continue
        if public_edition_is_listable(site_root, "cascadia", edition_dir.name):
            continue
        removed.append(str(edition_dir))
        wrote.append(str(edition_dir))
        if not dry_run:
            shutil.rmtree(edition_dir)
    return removed


def render_dispatch_index_for_dates(
    dispatch: DispatchConfig,
    edition_dates: list[str],
    site_root: Path | None = None,
    *,
    gaza_catchups: list[GazaHistoricalCatchupEntry] | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> str:
    latest = edition_dates[0] if edition_dates else ""
    signal_pack_note = ""
    if dispatch.slug == "cascadia":
        signal_pack_note = "\n    <p><strong>Cascadia Signal Pack</strong><br>Detailed downloadable records are being prepared for future release.</p>"
        signal_pack_note += (
            '\n    <div class="dispatch-subresource">'
            '<p><a href="/cascadia/detention-watch/">Cascadia Detention Watch</a></p>'
            '<p class="edition-date">Tracking immigration detention issues connected to Washington, Oregon, and Idaho, beginning with the Tacoma facility.</p>'
            '<p><a href="/cascadia/detention-watch/">Open Detention Watch</a></p>'
            '<p><a href="/cascadia/detention-watch/editions/2026-05-26/">Open the May 26, 2026 starting record</a></p>'
            "</div>"
        )
    description = (
        CASCADIA_PUBLIC_DESCRIPTION
        if dispatch.slug == "cascadia"
        else AMERICAN_PRESSURE_PUBLIC_DESCRIPTION
        if dispatch.slug == "american-pressure"
        else CARE_LINE_PUBLIC_DESCRIPTION
        if dispatch.slug == CARE_LINE_DISPATCH_SLUG
        else "Structured briefings compiled from traceable source records."
    )
    site_root = site_root or Path("output") / "site"
    gaza_status_line = ""
    gaza_recent_sections = ""
    if dispatch.slug == "gaza":
        edition_dates = [
            date
            for date in edition_dates
            if not _gaza_no_update_supersedes_edition(
                site_root,
                date,
                pages_repo=pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            )
        ]
        latest = edition_dates[0] if edition_dates else ""
        if gaza_catchups is None:
            gaza_catchups = discover_gaza_historical_catchups(site_root)
        gaza_rows = _gaza_public_history_rows_with_no_updates(
            site_root,
            edition_dates,
            gaza_catchups,
            gaza_publication_dates=gaza_publication_dates,
            pages_repo=pages_repo,
        )
        latest_readable = _gaza_latest_readable_archive_row(gaza_rows)
        if latest_readable is not None:
            latest = _gaza_history_row_date(latest_readable)
        recent = _render_gaza_readable_history_list(
            site_root,
            dispatch,
            gaza_rows,
            limit=GAZA_HOME_RECENT_EDITION_LIMIT,
        )
        recent_checks = _render_gaza_recent_checks_list(
            gaza_rows,
            limit=GAZA_HOME_RECENT_CHECK_LIMIT,
            since_date=latest,
        )
        latest_card = _gaza_landing_latest_card(site_root, dispatch, latest_readable)
        gaza_recent_sections = f"""
    <h2>Recent Checks</h2>
    <p class="gaza-checks-note">Recent monitoring checks that did not produce a public briefing. Full accountability history remains in the archive.</p>
    <ul class="edition-list gaza-check-list">
{recent_checks if recent_checks else "      <li>No recent no-update checks are currently listed.</li>"}
    </ul>
    <p class="gaza-checks-archive-link"><a href="archive.html">Open full archive history</a></p>
    <h2>Readable Briefings</h2>
    <ul class="edition-list gaza-readable-list">
{recent if recent else "      <li>No readable Gaza briefing is currently listed.</li>"}
    </ul>"""
    else:
        recent = "\n".join(
            render_edition_list_item(site_root, dispatch, date)
            for date in edition_dates[:GAZA_HOME_RECENT_EDITION_LIMIT]
        )
    map_link = ""
    dashboard_link = ""
    explainer_block = ""
    if dispatch.slug == "american-pressure":
        map_link = '\n    <p><a href="map/">View American Pressure Map</a></p>'
        if (site_root / "american-pressure" / "dashboard" / "index.html").exists():
            dashboard_link = '\n    <p><a href="dashboard/">View American Pressure Dashboard</a></p>'
        explainer_block = """
    <section class="section">
      <h2>What American Pressure Tracks</h2>
      <p><strong>What it tracks:</strong> Source-backed signs of household and community strain across food, housing, health care access, jobs, debt, local services, disaster recovery, transportation, benefits delivery, and childcare/schools.</p>
      <p><strong>What it does not claim:</strong> This is not a complete national census and does not measure every hardship event in the country.</p>
      <p><strong>How to read it:</strong> Each weekly edition links claims to source records. The map shows collected source-backed locations, not every affected place.</p>
    </section>"""
    elif dispatch.slug == "cascadia":
        map_link = '\n    <p><a href="map/">Open latest Cascadia pressure map</a></p>'
    elif dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        map_link = '\n    <p>No map is published for Care Line yet. Future maps will show where current source-backed healthcare-access pressure signals were found. Areas without markers should not be read as places without healthcare strain.</p>'
    latest_link = f'<p><a href="editions/{latest}/">Read the latest briefing</a></p>' if latest else "<p>No public edition is currently listed.</p>"
    latest_heading = "Latest Briefing"
    if dispatch.slug == "gaza":
        latest_heading = "Latest Readable Update"
        latest_link = latest_card
    elif dispatch.slug == "food-line" and latest:
        latest_row = briefing_presentation_for_edition(site_root, dispatch, latest)
        count = _count_label(latest_row)
        summary_parts = [latest_row.summary, count, latest_row.type_label]
        summary = " | ".join(part for part in summary_parts if part)
        summary_html = f"<p>{html.escape(summary)}</p>" if summary else ""
        latest_link = (
            '<article class="food-line-latest-card">'
            f'<p class="edition-date">{html.escape(latest)}</p>'
            f'<h3><a href="editions/{html.escape(latest)}/">{html.escape(latest_row.title)}</a></h3>'
            f"{summary_html}"
            f'<p><a class="button" href="editions/{html.escape(latest)}/">Read briefing</a></p>'
            "</article>"
        )
    gaza_audio_link = ""
    if dispatch.slug == "gaza" and (site_root / "gaza" / "audio" / "index.html").exists():
        gaza_audio_link = '\n    <p><a href="/gaza/audio/index.html">Gaza audio and transcript archive</a></p>'
    cascadia_intro = ""
    if dispatch.slug == "cascadia":
        latest_link = (
            f'<p><a href="editions/{latest}/">Read the most recent archived briefing</a></p>'
            if latest
            else "<p>No public edition is currently listed.</p>"
        )
        latest_heading = "Most recent archived briefing"
        cascadia_intro = "<p>Historical Cascadia archive. Cascadia is currently inactive; previously published briefings remain available for reference, and no scheduled new briefings are currently being produced.</p>"
    care_line_intro = ""
    care_line_at_a_glance = ""
    care_line_archive_link = ""
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        latest_summary = public_edition_subtitle(site_root, dispatch, latest) if latest else ""
        care_line_archive_link = '<p><a href="archive.html">Browse the Care Line archive</a></p>'
        if latest_summary:
            care_line_at_a_glance = (
                "\n    <section class=\"section\">"
                "<h2>At A Glance</h2>"
                f"<p>{html.escape(latest_summary)}</p>"
                f'<p><a href="editions/{latest}/source_table.html">Source table</a> | <a href="editions/{latest}/claim_ledger.html">Claim ledger</a></p>'
                "</section>"
            )
        map_link = (
            '\n    <p>No map is published for Care Line yet. Future maps will show where current source-backed healthcare-access '
            'pressure signals were found. Areas without markers should not be read as places without healthcare strain.</p>'
        )
    recent_sections = (
        gaza_recent_sections
        if dispatch.slug == "gaza"
        else f"""
    <h2>Recent Editions</h2>
    <ul class="food-line-recent-list">
{recent}
    </ul>"""
        if dispatch.slug == "food-line"
        else f"""
    <h2>Recent Editions</h2>
    <ul class="edition-list">
{recent}
    </ul>"""
    )
    map_section = f"""
    <h2>Pressure Map</h2>
    {map_link}
    {dashboard_link}""" if (map_link or dashboard_link) else ""
    main_class = "home home--gaza" if dispatch.slug == "gaza" else "home"
    body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="{main_class}">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">{html.escape(dispatch.tagline)}</p>
    {cascadia_intro}
    <p class="lede">{html.escape(description)}</p>
    {care_line_archive_link}
    <h2>{latest_heading}</h2>
    {latest_link}
    {gaza_status_line}
    {gaza_audio_link}
{map_section}
    {explainer_block}
    {care_line_at_a_glance}
    {signal_pack_note}
{recent_sections}
  </main>
{footer("")}"""
    rendered = page(dispatch.name, f"{BASE_URL}/{dispatch.slug}/", "assets/site.css", body, dispatch.name)
    return apply_gaza_home_layout(rendered) if dispatch.slug == "gaza" else rendered


def ensure_cascadia_source_tables(site_root: Path, dry_run: bool, wrote: list[str], warnings: list[str]) -> None:
    editions_root = site_root / "cascadia" / "editions"
    if not editions_root.exists():
        return
    try:
        from bluefern_dispatches.cascadia_render import render_cascadia_source_table_html
    except Exception as exc:  # pragma: no cover - defensive fallback
        warnings.append(f"could not import Cascadia source-table renderer: {exc}")
        return
    for edition_dir in sorted(path for path in editions_root.iterdir() if path.is_dir() and len(path.name) == 10):
        edition_date = edition_dir.name
        if not public_edition_is_listable(site_root, "cascadia", edition_date):
            continue
        sources_manifest_path = edition_dir / "sources_manifest.json"
        if not sources_manifest_path.exists():
            continue
        try:
            sources_manifest = json.loads(sources_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append(f"could not parse Cascadia sources manifest for source table: {sources_manifest_path}")
            continue
        if not isinstance(sources_manifest, list):
            continue
        manifest = public_edition_manifest(site_root, "cascadia", edition_date)
        coverage_label = str(manifest.get("coverage_label") or manifest.get("public_coverage_label") or "").strip() or None
        source_table_html = render_cascadia_source_table_html(edition_date, coverage_label, sources_manifest)
        write_text(edition_dir / "source_table.html", source_table_html, dry_run, wrote)


def render_archive(dispatch: DispatchConfig) -> str:
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <p class="lede">{html.escape(CARE_LINE_PUBLIC_DESCRIPTION)}</p>
    <p><a href="editions/{dispatch.edition_date}/">Read the latest briefing</a></p>
    <p><a href="editions/{dispatch.edition_date}/source_table.html">Open the source table</a> | <a href="editions/{dispatch.edition_date}/claim_ledger.html">Open the claim ledger</a></p>
    <ul class="edition-list">
      <li><span class="edition-date">{dispatch.edition_date}</span><a href="editions/{dispatch.edition_date}/">{html.escape(dispatch.name)} - {dispatch.edition_date}</a></li>
    </ul>
  </main>
{footer("")}"""
        return page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)
    body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <h1>Edition Archive</h1>
    <ul class="edition-list">
      <li><span class="edition-date">{dispatch.edition_date}</span><a href="editions/{dispatch.edition_date}/">{html.escape(dispatch.name)} - {dispatch.edition_date}</a></li>
    </ul>
  </main>
{footer("")}"""
    return page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)


def render_archive_for_dates(
    dispatch: DispatchConfig,
    edition_dates: list[str],
    site_root: Path | None = None,
    *,
    gaza_catchups: list[GazaHistoricalCatchupEntry] | None = None,
    retrospective_pages_root: Path | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> str:
    site_root = site_root or Path("output") / "site"
    gaza_audio_link = ""
    if dispatch.slug == "gaza" and (site_root / "gaza" / "audio" / "index.html").exists():
        gaza_audio_link = '\n    <p><a href="/gaza/audio/index.html">Gaza audio and transcript archive</a></p>'
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        items = "\n".join(
            render_edition_list_item(site_root, dispatch, date)
            for date in edition_dates
        )
        retrospective_entries = discover_deployed_retrospective_archive_entries(
            retrospective_pages_root,
            CARE_LINE_DISPATCH_SLUG,
        )
        retrospective_section = render_retrospective_recoveries_section(retrospective_entries)
        latest = edition_dates[0] if edition_dates else ""
        latest_link = f'<p><a href="editions/{latest}/">Read the latest briefing</a></p>' if latest else "<p>No public edition is currently listed.</p>"
        subtitle = public_edition_subtitle(site_root, dispatch, latest) if latest else ""
        source_link_block = f'<p><a href="editions/{latest}/source_table.html">Source table</a> | <a href="editions/{latest}/claim_ledger.html">Claim ledger</a></p>' if latest else ""
        body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <p class="lede">{html.escape(CARE_LINE_PUBLIC_DESCRIPTION)}</p>
    {latest_link}
    <p>{html.escape(subtitle or CARE_LINE_PUBLIC_DESCRIPTION)}</p>
    {source_link_block}
    <ul class="edition-list">
{items}
    </ul>
{retrospective_section.rstrip()}
  </main>
{footer("")}"""
        return page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)
    if dispatch.slug == "gaza":
        edition_dates = [
            date
            for date in edition_dates
            if not _gaza_no_update_supersedes_edition(
                site_root,
                date,
                pages_repo=pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            )
        ]
        if gaza_catchups is None:
            gaza_catchups = discover_gaza_historical_catchups(site_root)
        rows = _gaza_public_history_rows_with_no_updates(
            site_root,
            edition_dates,
            gaza_catchups,
            gaza_publication_dates=gaza_publication_dates,
            pages_repo=pages_repo,
        )
        grouped_archive = _render_gaza_archive_grouped_history(site_root, dispatch, rows)
        body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive archive--gaza">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <h1>Edition Archive</h1>
    {gaza_audio_link}
{grouped_archive}
  </main>
{footer("")}"""
        rendered = page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)
        return apply_gaza_archive_layout(rendered) if dispatch.slug == "gaza" else rendered
    if dispatch.slug == "food-line":
        items = "\n".join(
            render_briefing_archive_row(briefing_presentation_for_edition(site_root, dispatch, date))
            for date in edition_dates
        )
        latest = edition_dates[0] if edition_dates else ""
        latest_row = briefing_presentation_for_edition(site_root, dispatch, latest) if latest else None
        latest_link = f'<p><a href="editions/{latest}/">Read the latest briefing</a></p>' if latest else "<p>No public edition is currently listed.</p>"
        latest_title = latest_row.title if latest_row is not None else ""
        latest_count = _count_label(latest_row) if latest_row is not None else ""
        latest_detail = " | ".join(part for part in ((latest_row.summary if latest_row else ""), latest_count) if part)
        latest_detail_html = f"<p>{html.escape(latest_detail)}</p>" if latest_detail else ""
        body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive archive--food-line">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <h1>Food Line Archive</h1>
    {latest_link}
    <p>{html.escape(latest_title)}</p>
    {latest_detail_html}
    <ul class="edition-list archive-list food-line-archive-list">
{items}
    </ul>
  </main>
{footer("")}"""
        return page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)
    else:
        items = "\n".join(
            render_edition_list_item(site_root, dispatch, date)
            for date in edition_dates
        )
    body = f"""{header(dispatch.name, "", "archive.html")}
  <main class="archive">
    <section class="hero">
      <img class="hero-logo" src="assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">Archive</p>
    <h1>Edition Archive</h1>
    {gaza_audio_link}
    <ul class="edition-list">
{items}
    </ul>
  </main>
{footer("")}"""
    return page(f"{dispatch.name} Archive", f"{BASE_URL}/{dispatch.slug}/archive.html", "assets/site.css", body, dispatch.name)


def render_sources(stories: list[StoryRecord], sources: list[SourceRecord]) -> str:
    source_by_id = {source.source_id: source for source in sources}
    chunks = []
    for story in stories:
        if not story.included_in_public_summary:
            continue
        chunks.append(f"<h2>{html.escape(story.title)}</h2>")
        chunks.append(f"<p>{html.escape(story.summary)}</p>")
        if story.source_ids:
            chunks.append("<ul>")
            for source_id in story.source_ids:
                source = source_by_id[source_id]
                chunks.append(f'<li><a href="{html.escape(source.url)}" target="_blank" rel="noopener noreferrer">{html.escape(source.title)}</a> - {html.escape(source.publisher)}</li>')
            chunks.append("</ul>")
    return "\n".join(chunks)


def render_gaza_structured_sections(edition_date: str, stories: list[StoryRecord], sources: list[SourceRecord]) -> str:
    source_by_id = {source.source_id: source for source in sources}
    top_story = stories[0] if stories else None
    other_stories = stories[1:] if len(stories) > 1 else []
    chunks: list[str] = []
    chunks.append("<h1>Dispatches From Gaza</h1>")
    if stories:
        chunks.append("<h2>At A Glance</h2>")
        chunks.append("<ul>")
        for story in stories:
            chunks.append(f"<li>{html.escape(story.title)}</li>")
        chunks.append("</ul>")
        chunks.append("<h2>Top Story</h2>")
        if top_story:
            chunks.append(f"<article><h3>{html.escape(top_story.title)}</h3>")
            chunks.append(f"<p>{html.escape(top_story.summary)}</p>")
            chunks.append("<p><strong>Sources</strong></p><ul>")
            for source_id in top_story.source_ids:
                source = source_by_id.get(source_id)
                if source is None:
                    continue
                chunks.append(
                    f'<li><a href="{html.escape(source.url)}" target="_blank" rel="noopener noreferrer">{html.escape(source.title)}</a> - {html.escape(source.publisher)}</li>'
                )
            chunks.append("</ul></article>")
        chunks.append("<h2>Other Gaza Developments</h2>")
        if other_stories:
            for story in other_stories:
                chunks.append(f"<article><h3>{html.escape(story.title)}</h3>")
                chunks.append(f"<p>{html.escape(story.summary)}</p>")
                chunks.append("<p><strong>Sources</strong></p><ul>")
                for source_id in story.source_ids:
                    source = source_by_id.get(source_id)
                    if source is None:
                        continue
                    chunks.append(
                        f'<li><a href="{html.escape(source.url)}" target="_blank" rel="noopener noreferrer">{html.escape(source.title)}</a> - {html.escape(source.publisher)}</li>'
                    )
                chunks.append("</ul></article>")
        else:
            chunks.append("<p>No additional core Gaza developments cleared the public threshold for this edition.</p>")
        chunks.append("<h2>Palestinian Developments</h2>")
        chunks.append("<p>No additional source-backed Palestinian developments cleared the public threshold for this edition.</p>")
    else:
        chunks.append("<p>No source-backed Gaza stories were generated for this date. Add project-local source records before publishing factual coverage.</p>")
    chunks.append("<h2>Source Note</h2>")
    chunks.append("<p>This briefing is based only on saved source records. Each story includes source links so readers can verify where the information came from.</p>")
    return "\n".join(chunks)


def render_edition(dispatch: DispatchConfig) -> str:
    body_html = dispatch.body_html or render_sources(dispatch.stories, dispatch.sources)
    if dispatch.slug == "gaza":
        body_html = body_html.replace("Daily Briefing - 2026-05-03", f"Daily Briefing - {dispatch.edition_date}")
    body = f"""{header(dispatch.name, "../../", "../../archive.html", f"/{dispatch.slug}/")}
  <main class="briefing">
    <section class="hero">
      <img class="hero-logo" src="../../assets/{dispatch.logo}" alt="{html.escape(dispatch.name)}">
    </section>
    <p class="eyebrow">{html.escape(dispatch.tagline)} / {dispatch.edition_date}</p>
    {body_html}
  </main>
{footer("../../")}"""
    return page(f"{dispatch.name} - {dispatch.edition_date}", f"{BASE_URL}/{dispatch.slug}/editions/{dispatch.edition_date}/", "../../assets/site.css", body, dispatch.name)


def render_rss(dispatch: DispatchConfig) -> str:
    edition_url = f"{BASE_URL}/{dispatch.slug}/editions/{dispatch.edition_date}/"
    return f"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
<channel>
  <title>{html.escape(dispatch.name)}</title>
  <link>{BASE_URL}/{dispatch.slug}/</link>
  <description>{html.escape(CASCADIA_RSS_DESCRIPTION if dispatch.slug == "cascadia" else dispatch.tagline)}</description>
  <item>
    <title>{html.escape(dispatch.name)} - {dispatch.edition_date}</title>
    <link>{edition_url}</link>
    <guid>{edition_url}</guid>
  </item>
</channel>
</rss>
"""


def render_rss_for_dates(
    dispatch: DispatchConfig,
    edition_dates: list[str],
    site_root: Path | None = None,
    *,
    gaza_catchups: list[GazaHistoricalCatchupEntry] | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> str:
    site_root = site_root or Path("output") / "site"
    if dispatch.slug == "gaza":
        edition_dates = [
            date
            for date in edition_dates
            if not _gaza_no_update_supersedes_edition(
                site_root,
                date,
                pages_repo=pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            )
        ]
        if gaza_catchups is None:
            gaza_catchups = discover_gaza_historical_catchups(site_root)
        rendered_items: list[str] = []
        for kind, value in _gaza_public_history_rows(edition_dates, gaza_catchups):
            if kind == "catchup" and isinstance(value, GazaHistoricalCatchupEntry):
                published_datetime = datetime.fromisoformat(value.published_at.replace("Z", "+00:00")).astimezone(timezone.utc)
                rendered_items.append(
                    f"""  <item>
    <title>{html.escape(value.title)}</title>
    <link>{html.escape(value.public_url)}</link>
    <guid>{html.escape(value.public_url)}</guid>
    <pubDate>{format_datetime(published_datetime)}</pubDate>
    <description>{html.escape(value.description)}</description>
  </item>"""
                )
                continue
            date = str(value)
            rendered_items.append(
                f"""  <item>
    <title>{html.escape(dispatch.name)} - {html.escape(public_edition_label(site_root, dispatch, date))}</title>
    <link>{BASE_URL}/{dispatch.slug}/editions/{date}/</link>
    <guid>{BASE_URL}/{dispatch.slug}/editions/{date}/</guid>
    <description>{html.escape(public_edition_subtitle(site_root, dispatch, date) or public_edition_label(site_root, dispatch, date))}</description>
  </item>"""
            )
        items = "\n".join(rendered_items)
    else:
        items = "\n".join(
            f"""  <item>
    <title>{html.escape(dispatch.name)} - {html.escape(public_edition_label(site_root, dispatch, date))}</title>
    <link>{BASE_URL}/{dispatch.slug}/editions/{date}/</link>
    <guid>{BASE_URL}/{dispatch.slug}/editions/{date}/</guid>
    <description>{html.escape(public_edition_subtitle(site_root, dispatch, date) or public_edition_label(site_root, dispatch, date))}</description>
  </item>"""
            for date in edition_dates
        )
    return f"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
<channel>
  <title>{html.escape(dispatch.name)}</title>
  <link>{BASE_URL}/{dispatch.slug}/</link>
  <description>{html.escape(CASCADIA_RSS_DESCRIPTION if dispatch.slug == "cascadia" else dispatch.tagline)}</description>
{items}
</channel>
</rss>
"""


def build_manifests(dispatch: DispatchConfig, site_root: Path, backup_root: Path, generated_at: str, warnings: list[str], errors: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    public_dir = site_root / dispatch.slug / "editions" / dispatch.edition_date
    backup_dir = backup_root / dispatch.slug / dispatch.edition_date
    source_manifest_public = public_dir / "sources_manifest.json"
    curation_manifest_public = public_dir / "curation_manifest.json"
    extra_public_artifacts: list[str] = []
    care_line_records: list[Any] = []
    care_line_public_records: list[Any] = []
    care_line_edition_mode = ""
    care_line_diagnostics: dict[str, Any] = {}
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        care_line_records = dispatch.raw_records or [row.__dict__ if not isinstance(row, dict) else row for row in dispatch.sources]
        care_line_public_records = [row for row in care_line_records if care_line_record_is_public(row)]
        care_line_edition_mode = "current_update" if care_line_public_records else "no_current_update"
        care_line_diagnostics = care_line_review_diagnostics(care_line_records)
        approved_release = load_care_line_approved_release(site_root.parents[1], dispatch.edition_date)
        extra_public_artifacts = [
            str(public_dir / "source_table.html"),
            str(public_dir / "claim_ledger.html"),
        ]
    public_artifacts = [str(public_dir / "index.html"), str(source_manifest_public), str(curation_manifest_public), *extra_public_artifacts]
    def _record_value(record: Any, key: str, default: Any = None) -> Any:
        if isinstance(record, dict):
            return record.get(key, default)
        return getattr(record, key, default)

    claim_count = len([story for story in dispatch.stories if story.included_in_public_summary])
    qualified_public_claim_count = claim_count
    lead_signal_count = len([story for story in dispatch.stories if story.score >= 100]) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0
    if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
        claim_count = len(care_line_public_records)
        qualified_public_claim_count = len(care_line_public_records)
        if approved_release is not None:
            source_adequacy_label = str(approved_release.proposal.get("source_adequacy_label") or "Limited-source update").strip()
            source_adequacy_status = str(approved_release.proposal.get("source_adequacy_status") or "LIMITED_SOURCE_UPDATE").strip()
            public_archive_title = source_adequacy_label or care_line_public_archive_title_for_records(care_line_records)
            public_archive_subtitle = str(approved_release.proposal.get("edition_summary") or care_line_summary_for_records(care_line_records)).strip()
            public_summary = public_archive_subtitle
        else:
            source_adequacy_label = ""
            source_adequacy_status = ""
            public_archive_title = (
                care_line_public_archive_title_for_records(care_line_records)
                if care_line_public_records
                else f"{dispatch.edition_date} — No current update"
            )
            public_archive_subtitle = care_line_summary_for_records(care_line_records) if care_line_public_records else care_line_no_current_update_summary()
            public_summary = (
                care_line_summary_for_records(care_line_records)
                if care_line_public_records
                else care_line_no_current_update_summary()
            )
    edition_manifest = {
        "dispatch_name": dispatch.name,
        "dispatch_slug": dispatch.slug,
        "public_visible": dispatch_public_visible(dispatch.slug),
        "edition_date": dispatch.edition_date,
        "generated_at": generated_at,
        "public_url": f"{BASE_URL}/{dispatch.slug}/editions/{dispatch.edition_date}/",
        "local_output_path": str(public_dir),
        "local_backup_path": str(backup_dir),
        "template_version": TEMPLATE_VERSION,
        "source_count": (
            len(care_line_records)
            if dispatch.slug == CARE_LINE_DISPATCH_SLUG and care_line_public_records
            else 0
            if dispatch.slug == CARE_LINE_DISPATCH_SLUG
            else len(dispatch.sources)
        ),
        "story_count": len(care_line_public_records) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else len(dispatch.stories),
        "source_manifest_path": str(source_manifest_public),
        "curation_manifest_path": str(curation_manifest_public),
        "free_public_artifacts": public_artifacts,
        "paid_or_detail_artifacts": [],
        "claim_count": claim_count if dispatch.slug != CARE_LINE_DISPATCH_SLUG else len(care_line_public_records),
        "qualified_public_claim_count": qualified_public_claim_count if dispatch.slug != CARE_LINE_DISPATCH_SLUG else len(care_line_public_records),
        "lead_signal_count": lead_signal_count,
        "public_signal_count": len(care_line_public_records) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "public_rendered": True if dispatch.slug == CARE_LINE_DISPATCH_SLUG else True,
        "stale_current_signal_count": len([row for row in care_line_records if str(_record_value(row, "freshness_role") or "") == "stale_current_signal"]) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "resource_only_count": len([row for row in care_line_records if str(_record_value(row, "exclusion_reason") or "") == "resource_only_baseline"]) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "wrapper_candidate_count": int(care_line_diagnostics.get("wrapper_candidate_count") or 0) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "secondary_query_count": int(care_line_diagnostics.get("secondary_query_count") or 0) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "qualified_but_not_public_count": int(care_line_diagnostics.get("qualified_but_not_public_count") or 0) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "source_families": list(care_line_diagnostics.get("source_families") or []) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else [],
        "pressure_source_count_by_family": care_line_diagnostics.get("pressure_source_count_by_family") if dispatch.slug == CARE_LINE_DISPATCH_SLUG else {},
        "pressure_source_count_by_state": care_line_diagnostics.get("pressure_source_count_by_state") if dispatch.slug == CARE_LINE_DISPATCH_SLUG else {},
        "exclusion_reason_counts": care_line_diagnostics.get("exclusion_reason_counts") if dispatch.slug == CARE_LINE_DISPATCH_SLUG else {},
        "exclusion_reason_summary": care_line_diagnostics.get("exclusion_reason_summary") if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "discovery_gap_check": care_line_diagnostics if dispatch.slug == CARE_LINE_DISPATCH_SLUG else {},
        "public_summary": (
            public_summary if dispatch.slug == CARE_LINE_DISPATCH_SLUG else ""
        ),
        "public_archive_title": (
            public_archive_title if dispatch.slug == CARE_LINE_DISPATCH_SLUG else ""
        ),
        "public_archive_subtitle": (
            public_archive_subtitle if dispatch.slug == CARE_LINE_DISPATCH_SLUG else ""
        ),
        "source_adequacy_status": source_adequacy_status if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "source_adequacy_label": source_adequacy_label if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "edition_mode": care_line_edition_mode if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "reviewed_source_count": len(care_line_records) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "excluded_source_count": len([row for row in care_line_records if not care_line_record_is_public(row)]) if dispatch.slug == CARE_LINE_DISPATCH_SLUG else 0,
        "source_table_path": f"/{dispatch.slug}/editions/{dispatch.edition_date}/source_table.html" if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "claim_ledger_path": f"/{dispatch.slug}/editions/{dispatch.edition_date}/claim_ledger.html" if dispatch.slug == CARE_LINE_DISPATCH_SLUG else "",
        "future_paid_fields_todo": [
            "county_fips",
            "state",
            "county",
            "food_pressure_score",
            "health_access_pressure_score",
            "household_cost_pressure_score",
            "environmental_pressure_score",
            "local_system_strain_score",
            "source_count",
            "confidence_label",
            "latest_update_date",
            "movement_since_last_period",
        ]
        if dispatch.slug == "american-pressure"
        else [],
        "detail_artifacts_publicly_exposed": False,
        "warnings": warnings,
        "errors": errors,
    }
    return edition_manifest, asdicts(dispatch.sources), asdicts(dispatch.stories)


def build_site(
    root: Path,
    dry_run: bool = False,
    backup_root: Path = DEFAULT_BACKUP_ROOT,
    only_dispatches: tuple[str, ...] = (),
    public_max_dates: dict[str, str] | None = None,
    dispatch_seed_dates: dict[str, str] | None = None,
    pages_repo: Path | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
) -> dict[str, Any]:
    lexical_root = Path(root)
    lexical_pages_repo = Path(pages_repo) if pages_repo is not None else None
    if not only_dispatches or "gaza" in only_dispatches:
        _reconciliation_assert_ordinary_path(lexical_root)
        if lexical_pages_repo is not None:
            _reconciliation_assert_ordinary_path(lexical_pages_repo)
    root = lexical_root.resolve()
    site_root = root / "output" / "site"
    detail_roots = [root / "output" / name for name in DETAIL_ROOT_NAMES]
    generated_at = datetime.now(timezone.utc).isoformat()
    warnings: list[str] = []
    errors: list[str] = []
    publication_scope: dict[str, Any] = {
        "selected_dispatches": list(only_dispatches),
        "selected_event_ids": [],
        "selected_source_record_ids": [],
        "generated_output_paths": [],
        "publication_state_paths": [],
        "approved_social_card_overrides": [],
        "excluded_records": [],
        "exclusion_reasons": {},
    }
    care_line_signal_wire: dict[str, Any] | None = None
    dispatch_seed_dates = dispatch_seed_dates or {}
    public_max_dates = public_max_dates or {}
    care_line_seed_date = dispatch_seed_dates.get("care-line") or _latest_care_line_fixture_date(root) or datetime.now(timezone.utc).date().isoformat()
    approved_care_line_release = load_care_line_approved_release(root, care_line_seed_date)
    if approved_care_line_release is not None:
        care_line_signal_wire = {"ok": True, "skipped": True, "approved_release": True}
    if tuple(only_dispatches) == (CARE_LINE_DISPATCH_SLUG,):
        try:
            if care_line_signal_wire is None:
                try:
                    from bluefern_dispatches.universal_events.care_line_signal_wire import build_care_line_signal_wire_publication
                except ModuleNotFoundError as exc:
                    care_line_signal_wire = {"ok": True, "skipped": True, "warnings": [f"care-line signal wire dependency unavailable: {exc}"]}
                else:
                    care_line_signal_wire = build_care_line_signal_wire_publication(root, generated_at=generated_at)
            if not care_line_signal_wire.get("skipped"):
                manifest = care_line_signal_wire.get("publication_manifest") or {}
                publication_scope["selected_event_ids"] = list(manifest.get("event_ids") or [])
                publication_scope["selected_source_record_ids"] = list(manifest.get("selected_record_ids") or [])
                deferred = list(manifest.get("deferred_record_ids") or [])
                closed = list(manifest.get("closed_record_ids") or [])
                publication_scope["excluded_records"] = deferred + closed
                publication_scope["exclusion_reasons"] = {
                    **{record_id: "deferred or awaiting evidence review" for record_id in deferred},
                    **{record_id: "rejected or closed from public release" for record_id in closed},
                }
                publication_scope["approved_social_card_overrides"] = sorted(
                    str(event.get("event_id"))
                    for event in (care_line_signal_wire.get("events") or [])
                    if isinstance(event, dict) and event.get("event_id")
                )
                publication_scope["timestamp_decisions"] = {
                    "public_published_at": manifest.get("public_published_at"),
                    "last_updated_at": manifest.get("last_updated_at"),
                    "content_hash_fields": list(manifest.get("public_content_hash_fields") or []),
                }
        except Exception as exc:
            errors.append(f"care-line signal wire generation failed: {exc}")
            care_line_signal_wire = {"ok": False, "skipped": False, "errors": [str(exc)]}
    all_dispatches = seed_dispatches(
        root,
        generated_at,
        warnings,
        errors,
        dispatch_seed_dates=dispatch_seed_dates,
        publication_scope=publication_scope,
    )
    dispatches = all_dispatches
    if only_dispatches:
        dispatches = [dispatch for dispatch in all_dispatches if dispatch.slug in only_dispatches]
    if not only_dispatches or "gaza" in only_dispatches:
        # The immutable-history consumer supports a bounded new-edition build,
        # not generic/no-update rebuilding or a ceiling hiding an older seed.
        # Retain the old fail-closed contract for those unsupported active cases.
        gaza_dates = [dispatch.edition_date for dispatch in dispatches if dispatch.slug == "gaza"]
        bounded_date = public_max_dates.get("gaza")
        if not bounded_date or tuple(gaza_publication_dates) != (bounded_date,) or gaza_dates != [bounded_date]:
            from .gaza_corrected_manifest_reader import assert_generic_reconciliation_allowed
            assert_generic_reconciliation_allowed(root, site_root, pages_repo)
    errors.extend(validate_traceability(all_dispatches))
    errors.extend(ensure_public_detail_separation(site_root, detail_roots))
    wrote: list[str] = []
    public_urls = [f"{BASE_URL}/"]
    backfilled_public_editions: list[dict[str, str]] = []
    skipped_backfill_editions: list[dict[str, str]] = []
    gaza_reconcile: dict[str, list[dict[str, str]]] = {
        "discovered": [],
        "backfilled": [],
        "skipped": [],
        "archive_entries": [],
    }
    care_line_reconcile: dict[str, list[dict[str, str]]] = {
        "discovered": [],
        "backfilled": [],
        "skipped": [],
    }

    for asset in PUBLIC_SITE_ASSETS:
        copy_asset(root / "assets" / asset, site_root / "assets" / asset, dry_run, wrote, warnings)
    copy_asset(root / "assets" / "food-line-logo.png", site_root / "food-line" / "assets" / "food-line-logo.png", dry_run, wrote, warnings)
    copy_asset(root / "assets" / "food-line-dispatch-social.jpg", site_root / "food-line" / "assets" / "food-line-dispatch-social.jpg", dry_run, wrote, warnings)
    copy_asset(root / "assets" / "food-line-dispatch-social.png", site_root / "food-line" / "assets" / "food-line-dispatch-social.png", dry_run, wrote, warnings)
    copy_asset(root / "assets" / "care-line-logo.png", site_root / "care-line" / "assets" / "care-line-logo.png", dry_run, wrote, warnings)
    copy_asset(root / "assets" / "care-line-dispatch-social.png", site_root / "care-line" / "assets" / "care-line-dispatch-social.png", dry_run, wrote, warnings)
    copy_asset(root / "assets" / "care-line-mark.png", site_root / "care-line" / "assets" / "care-line-mark.png", dry_run, wrote, warnings)

    try:
        from bluefern_dispatches.cascadia_detention_watch import build_detention_watch

        cascadia_dates = discover_public_edition_dates(site_root, "cascadia")
        detention_date = cascadia_dates[0] if cascadia_dates else datetime.now(timezone.utc).date().isoformat()
        detention_result = build_detention_watch(root, edition_date=detention_date, dry_run=dry_run)
        if detention_result.get("ok"):
            detention_paths = detention_result.get("paths") if isinstance(detention_result.get("paths"), dict) else {}
            for _label, path in detention_paths.items():
                if path:
                    wrote.append(str(path))
        else:
            warnings.extend([f"detention watch generation skipped: {msg}" for msg in detention_result.get("errors", [])])
    except Exception as exc:
        warnings.append(f"detention watch generation failed: {exc}")

    backfilled_public_editions, skipped_backfill_editions = backfill_public_editions_from_dispatch_output(
        root,
        site_root,
        dry_run=dry_run,
        wrote=wrote,
        only_dispatches=only_dispatches,
    )
    if (not only_dispatches) or (CARE_LINE_DISPATCH_SLUG in only_dispatches):
        care_line_reconcile = reconcile_care_line_public_editions_from_pages(
            site_root,
            pages_repo.resolve() if pages_repo is not None else None,
            dry_run=dry_run,
            wrote=wrote,
        )
    if not only_dispatches or "gaza" in only_dispatches:
        gaza_reconcile = reconcile_gaza_public_editions(
            root,
            site_root,
            dry_run=dry_run,
            wrote=wrote,
            pages_repo=lexical_pages_repo.resolve() if lexical_pages_repo is not None else None,
            backup_root=backup_root,
            max_public_date=public_max_dates.get("gaza"),
        )

    if not only_dispatches:
        write_text(site_root / "index.html", render_root(all_dispatches), dry_run, wrote)
    for dispatch in dispatches:
        max_public_date = public_max_dates.get(dispatch.slug)
        skip_current_edition = bool(max_public_date and dispatch.edition_date > max_public_date)
        public_urls.append(f"{BASE_URL}/{dispatch.slug}/")
        dispatch_public_root = site_root / dispatch.slug
        dispatch_public_edition = dispatch_public_root / "editions" / dispatch.edition_date
        backup_dir = backup_root / dispatch.slug / dispatch.edition_date
        dispatch_assets = ["site.css", dispatch.logo, "bluefern.png"]
        if dispatch.slug == "gaza":
            dispatch_assets.append("archive-filters.js")
        for asset in dispatch_assets:
            copy_asset(root / "assets" / asset, dispatch_public_root / "assets" / asset, dry_run, wrote, warnings)
        write_text(dispatch_public_root / "index.html", render_dispatch_index(dispatch), dry_run, wrote)
        write_text(dispatch_public_root / "archive.html", render_archive(dispatch), dry_run, wrote)
        write_text(dispatch_public_root / "rss.xml", render_rss(dispatch), dry_run, wrote)
        copied_real_edition = (
            (
                dispatch.slug in {"cascadia", "gaza", "american-pressure", "food-line", CARE_LINE_DISPATCH_SLUG}
                and copy_real_dispatch_edition(root, dispatch.slug, dispatch.edition_date, site_root, dry_run, wrote)
            )
            if not skip_current_edition
            else False
        )
        if dispatch.slug == "gaza" and not copied_real_edition:
            seed_candidates = [
                {
                    "source_record_id": source.source_id,
                    "title": source.title,
                    "url": source.url,
                    "canonical_url": source.url,
                    "publisher": source.publisher,
                    "published_at": source.published_at,
                    "retrieved_at": source.retrieved_at,
                    "category_hint": "humanitarian",
                }
                for source in dispatch.sources
            ]
            filtered_candidates, dedupe_report = filter_recent_duplicate_sources(root, dispatch.edition_date, seed_candidates, lookback_days=7)
            dedupe_report_path = root / "data" / "dispatches" / "gaza" / "editions" / dispatch.edition_date / "dedupe_report.json"
            write_text(dedupe_report_path, json.dumps(dedupe_report, indent=2), dry_run, wrote)
            if dedupe_report.get("suppressed_candidate_count", 0):
                warnings.append(
                    f"gaza synthetic fallback suppressed {dedupe_report['suppressed_candidate_count']} repeated candidates via cross-edition dedupe"
                )
            active_filtered_candidates = [
                candidate
                for candidate in filtered_candidates
                if not str(candidate.get("story_selection_excluded_reason") or "").strip()
            ]
            if dedupe_report.get("input_candidate_count", 0) > 0 and not active_filtered_candidates:
                errors.append("No new source-backed Gaza developments after cross-edition dedupe; refusing to publish repeated edition.")
                continue
            kept_ids = {str(item.get("source_record_id") or "") for item in active_filtered_candidates}
            kept_sources = [source for source in dispatch.sources if source.source_id in kept_ids]
            kept_stories = [
                story
                for story in dispatch.stories
                if any(source_id in kept_ids for source_id in story.source_ids)
            ]
            dispatch = DispatchConfig(
                slug=dispatch.slug,
                name=dispatch.name,
                edition_date=dispatch.edition_date,
                tagline=dispatch.tagline,
                logo=dispatch.logo,
                sources=kept_sources,
                stories=kept_stories,
                body_html=render_gaza_structured_sections(dispatch.edition_date, kept_stories, kept_sources),
                detail_artifacts=dispatch.detail_artifacts or [],
            )
        if skip_current_edition:
            pass
        elif copied_real_edition:
            public_urls.append(f"{BASE_URL}/{dispatch.slug}/editions/{dispatch.edition_date}/")
        elif dispatch.slug != "cascadia":
            public_urls.append(f"{BASE_URL}/{dispatch.slug}/editions/{dispatch.edition_date}/")
            edition_html = render_edition(dispatch)
            write_text(dispatch_public_edition / "index.html", edition_html, dry_run, wrote)
            edition_manifest, sources_manifest, curation_manifest = build_manifests(dispatch, site_root, backup_root, generated_at, warnings, errors)
            write_text(dispatch_public_edition / "edition_manifest.json", json.dumps(edition_manifest, indent=2), dry_run, wrote)
            write_text(dispatch_public_edition / "sources_manifest.json", json.dumps(sources_manifest, indent=2), dry_run, wrote)
            write_text(dispatch_public_edition / "curation_manifest.json", json.dumps(curation_manifest, indent=2), dry_run, wrote)
            if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
                care_line_records = dispatch.raw_records or [row.__dict__ if not isinstance(row, dict) else row for row in dispatch.sources]
                care_line_public_records = [row for row in care_line_records if care_line_record_is_public(row)]
                care_line_artifact_records = care_line_records if care_line_public_records else []
                write_text(dispatch_public_edition / "source_table.html", render_care_line_source_table_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
                write_text(dispatch_public_edition / "claim_ledger.html", render_care_line_claim_ledger_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
            if dispatch.slug in {"gaza", "american-pressure", "food-line", CARE_LINE_DISPATCH_SLUG}:
                dispatch_output_edition = root / "output" / "dispatches" / dispatch.slug / "editions" / dispatch.edition_date
                write_text(dispatch_output_edition / "index.html", edition_html, dry_run, wrote)
                if dispatch.slug == "american-pressure":
                    write_text(dispatch_output_edition / "edition.html", edition_html, dry_run, wrote)
                    write_text(dispatch_output_edition / "edition.md", dispatch.body_html or "", dry_run, wrote)
                if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
                    care_line_records = dispatch.raw_records or [row.__dict__ if not isinstance(row, dict) else row for row in dispatch.sources]
                    care_line_public_records = [row for row in care_line_records if care_line_record_is_public(row)]
                    care_line_artifact_records = care_line_records if care_line_public_records else []
                    write_text(dispatch_output_edition / "source_table.html", render_care_line_source_table_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
                    write_text(dispatch_output_edition / "claim_ledger.html", render_care_line_claim_ledger_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
                write_text(dispatch_output_edition / "edition_manifest.json", json.dumps(edition_manifest, indent=2), dry_run, wrote)
                write_text(dispatch_output_edition / "sources_manifest.json", json.dumps(sources_manifest, indent=2), dry_run, wrote)
                write_text(dispatch_output_edition / "curation_manifest.json", json.dumps(curation_manifest, indent=2), dry_run, wrote)
            write_text(backup_dir / "index.html", edition_html, dry_run, wrote)
            write_text(backup_dir / "edition_manifest.json", json.dumps(edition_manifest, indent=2), dry_run, wrote)
            write_text(backup_dir / "sources_manifest.json", json.dumps(sources_manifest, indent=2), dry_run, wrote)
            write_text(backup_dir / "curation_manifest.json", json.dumps(curation_manifest, indent=2), dry_run, wrote)
            if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
                care_line_records = dispatch.raw_records or [row.__dict__ if not isinstance(row, dict) else row for row in dispatch.sources]
                care_line_public_records = [row for row in care_line_records if care_line_record_is_public(row)]
                care_line_artifact_records = care_line_records if care_line_public_records else []
                write_text(backup_dir / "source_table.html", render_care_line_source_table_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
                write_text(backup_dir / "claim_ledger.html", render_care_line_claim_ledger_html(care_line_artifact_records, dispatch.edition_date), dry_run, wrote)
            write_text(backup_dir / "run_manifest.json", json.dumps({"generated_at": generated_at, "dry_run": dry_run, "warnings": warnings, "errors": errors}, indent=2), dry_run, wrote)
        if dispatch.slug in {"gaza", "cascadia", "american-pressure", "food-line", CARE_LINE_DISPATCH_SLUG}:
            if dispatch.slug == "cascadia":
                remove_unlistable_public_cascadia_editions(site_root, dry_run, wrote)
                ensure_cascadia_source_tables(site_root, dry_run, wrote, warnings)
            if dispatch.slug == CARE_LINE_DISPATCH_SLUG:
                report = care_line_public_edition_report(site_root, dispatch.edition_date)
                if not report.get("listable"):
                    warnings.append(
                        f"care-line edition {dispatch.edition_date} did not meet listability checks: "
                        f"{'; '.join(str(item) for item in report.get('reasons') or []) or 'no specific reason recorded'}"
                    )
            edition_dates = discover_public_edition_dates(
                site_root,
                dispatch.slug,
                max_edition_date=max_public_date,
                pages_repo=pages_repo,
                gaza_publication_dates=gaza_publication_dates if dispatch.slug == "gaza" else (),
            )
            if dispatch.edition_date not in edition_dates and (
                _gaza_public_edition_is_listable(
                    site_root,
                    dispatch.edition_date,
                    pages_repo,
                    gaza_publication_dates=gaza_publication_dates,
                )
                if dispatch.slug == "gaza"
                else public_edition_is_listable(site_root, dispatch.slug, dispatch.edition_date)
            ):
                if not max_public_date or dispatch.edition_date <= max_public_date:
                    edition_dates = sorted([*edition_dates, dispatch.edition_date], reverse=True)
            if dispatch.slug == "american-pressure" and edition_dates:
                _refresh_american_pressure_map_route(site_root, edition_dates[0], dry_run, wrote)
            gaza_catchups = (
                discover_gaza_historical_catchups(
                    site_root,
                    pages_repo=pages_repo,
                    max_public_date=max_public_date,
                )
                if dispatch.slug == "gaza"
                else None
            )
            write_text(
                dispatch_public_root / "index.html",
                render_dispatch_index_for_dates(
                    dispatch,
                    edition_dates,
                    site_root,
                    gaza_catchups=gaza_catchups,
                    gaza_publication_dates=gaza_publication_dates if dispatch.slug == "gaza" else (),
                    pages_repo=pages_repo if dispatch.slug == "gaza" else None,
                ),
                dry_run,
                wrote,
            )
            write_text(
                dispatch_public_root / "archive.html",
                render_archive_for_dates(
                    dispatch,
                    edition_dates,
                    site_root,
                    gaza_catchups=gaza_catchups,
                    gaza_publication_dates=gaza_publication_dates if dispatch.slug == "gaza" else (),
                    pages_repo=pages_repo if dispatch.slug == "gaza" else None,
                ),
                dry_run,
                wrote,
            )
            write_text(
                dispatch_public_root / "rss.xml",
                render_rss_for_dates(
                    dispatch,
                    edition_dates,
                    site_root,
                    gaza_catchups=gaza_catchups,
                    gaza_publication_dates=gaza_publication_dates if dispatch.slug == "gaza" else (),
                    pages_repo=pages_repo if dispatch.slug == "gaza" else None,
                ),
                dry_run,
                wrote,
            )
        # The generic date-derived render above can omit historical Pages
        # rows. Reapply the authoritative baseline after those writes.
        if (
            dispatch.slug == "gaza"
            and pages_repo is not None
            and not skip_current_edition
            and dispatch.edition_date in gaza_publication_dates
            and _gaza_public_edition_is_listable(
                site_root,
                dispatch.edition_date,
                pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            )
        ):
            _gaza_aggregate_render_from_pages_history(
                site_root,
                dispatch,
                dispatch.edition_date,
                pages_repo,
                dry_run=dry_run,
                wrote=wrote,
            )
    if not only_dispatches or CARE_LINE_DISPATCH_SLUG in only_dispatches:
        try:
            if care_line_signal_wire is None:
                try:
                    from bluefern_dispatches.universal_events.care_line_signal_wire import build_care_line_signal_wire_publication
                except ModuleNotFoundError as exc:
                    care_line_signal_wire = {"ok": True, "skipped": True, "warnings": [f"care-line signal wire dependency unavailable: {exc}"]}
                else:
                    care_line_signal_wire = build_care_line_signal_wire_publication(root, generated_at=generated_at)
            if care_line_signal_wire.get("ok") and not care_line_signal_wire.get("skipped"):
                publication_scope["generated_output_paths"] = sorted(
                    str(artifact.get("path"))
                    for artifact in care_line_signal_wire.get("site_artifacts") or []
                    if isinstance(artifact, dict) and artifact.get("path")
                )
                publication_scope["publication_state_paths"] = sorted(
                    str(artifact.get("path"))
                    for artifact in care_line_signal_wire.get("publication_state_artifacts") or []
                    if isinstance(artifact, dict) and artifact.get("path")
                )
                for artifact in care_line_signal_wire.get("publication_state_artifacts") or []:
                    artifact_path = Path(str(artifact["path"]))
                    if not artifact_path.is_absolute():
                        artifact_path = root / artifact_path
                    content = artifact["content"]
                    if isinstance(content, (bytes, bytearray)):
                        write_bytes(artifact_path, bytes(content), dry_run, wrote)
                    else:
                        write_text(artifact_path, str(content), dry_run, wrote)
                for artifact in care_line_signal_wire.get("shadow_artifacts") or []:
                    artifact_path = Path(str(artifact["path"]))
                    if not artifact_path.is_absolute():
                        artifact_path = root / artifact_path
                    content = artifact["content"]
                    if isinstance(content, (bytes, bytearray)):
                        write_bytes(artifact_path, bytes(content), dry_run, wrote)
                    else:
                        write_text(artifact_path, str(content), dry_run, wrote)
                for artifact in care_line_signal_wire.get("site_artifacts") or []:
                    artifact_path = Path(str(artifact["path"]))
                    if not artifact_path.is_absolute():
                        artifact_path = root / artifact_path
                    content = artifact["content"]
                    if isinstance(content, (bytes, bytearray)):
                        write_bytes(artifact_path, bytes(content), dry_run, wrote)
                    else:
                        write_text(artifact_path, str(content), dry_run, wrote)
                public_urls.extend(str(url) for url in care_line_signal_wire.get("public_urls") or [])
        except Exception as exc:
            errors.append(f"care-line signal wire generation failed: {exc}")
    if (not dry_run) and (not only_dispatches or "gaza" in only_dispatches) and pages_repo is not None:
        _preserve_gaza_pages_audio_history_for_candidate(
            site_root,
            pages_repo,
            gaza_publication_dates=gaza_publication_dates,
        )
    ensure_public_html_favicons(site_root, dry_run, wrote)
    return {
        "ok": not errors,
        "dry_run": dry_run,
        "would_push": False,
        "pushed": False,
        "public_urls": public_urls,
        "backup_root": str(backup_root),
        "wrote": wrote,
        "backfilled_public_editions": backfilled_public_editions,
        "skipped_backfill_editions": skipped_backfill_editions,
        "gaza_editions_discovered": gaza_reconcile.get("discovered", []),
        "gaza_editions_backfilled": gaza_reconcile.get("backfilled", []),
        "gaza_editions_skipped": gaza_reconcile.get("skipped", []),
        "gaza_archive_entries_written": gaza_reconcile.get("archive_entries", []),
        "care_line_pages_editions_discovered": care_line_reconcile.get("discovered", []),
        "care_line_pages_editions_backfilled": care_line_reconcile.get("backfilled", []),
        "care_line_pages_editions_skipped": care_line_reconcile.get("skipped", []),
        "warnings": warnings,
        "errors": errors,
        "publication_scope": publication_scope,
        "paid_detail_excluded_from_public": True,
    }


def _expected_dispatches_for_date_checks(
    expect_date: str | None,
    expect_dispatches: tuple[str, ...],
    only_dispatches: tuple[str, ...],
) -> tuple[str, ...]:
    if expect_dispatches:
        dispatches_to_check = expect_dispatches
    elif expect_date and only_dispatches:
        dispatches_to_check = tuple(slug for slug in only_dispatches if slug in {"gaza", "cascadia", "american-pressure", "food-line", CARE_LINE_DISPATCH_SLUG})
    else:
        dispatches_to_check = ALL_EXPECT_DISPATCHES
    if only_dispatches:
        scoped = tuple(slug for slug in dispatches_to_check if slug in only_dispatches)
        if scoped:
            dispatches_to_check = scoped
    return dispatches_to_check


def _validate_build_public_urls_expected_date(
    build: dict[str, Any],
    expect_date: str | None,
    expect_dispatches: tuple[str, ...],
    only_dispatches: tuple[str, ...],
    site_root: Path | None = None,
) -> list[str]:
    if not expect_date:
        return []
    # Strict selected-public-URL date matching is meaningful only for scoped
    # publish runs where --only-dispatch is set.
    if not only_dispatches:
        return []
    errors: list[str] = []
    dispatches_to_check = tuple(expect_dispatches)
    public_urls = [str(url) for url in build.get("public_urls", [])]
    for dispatch_slug in dispatches_to_check:
        marker = f"/{dispatch_slug}/editions/"
        seen_dates: set[str] = set()
        for url in public_urls:
            if marker not in url:
                continue
            tail = url.split(marker, 1)[1].strip("/")
            candidate = tail.split("/", 1)[0]
            if len(candidate) == 10:
                seen_dates.add(candidate)
        if seen_dates and seen_dates != {expect_date}:
            if site_root is not None and public_edition_is_listable(site_root, dispatch_slug, expect_date):
                continue
            errors.append(
                f"expected {dispatch_slug} edition date {expect_date}, but selected public URLs include: {', '.join(sorted(seen_dates))}"
            )
    return errors


def _filter_dispatches_for_strict_expected_url_check(
    site_root: Path,
    expect_date: str | None,
    dispatches_to_check: tuple[str, ...],
) -> tuple[str, ...]:
    if not expect_date:
        return ()
    eligible: list[str] = []
    for dispatch_slug in dispatches_to_check:
        dispatch_edition = site_root.parents[1] / "dispatches" / dispatch_slug / "editions" / expect_date
        # Strict public-URL date checks are only reliable when we have a
        # concrete dispatch build artifact for the expected date.
        if dispatch_edition.exists():
            eligible.append(dispatch_slug)
    return tuple(eligible)


def is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _copy_missing_gaza_pages_public_records(
    candidate_site_root: Path,
    pages_repo: Path,
    *,
    max_public_date: str | None = None,
) -> None:
    pages_editions_root = pages_repo / "gaza" / "editions"
    candidate_editions_root = candidate_site_root / "gaza" / "editions"
    if pages_editions_root.exists():
        for source_dir in sorted(path for path in pages_editions_root.iterdir() if path.is_dir() and len(path.name) == 10):
            if max_public_date and source_dir.name > max_public_date:
                continue
            if not _edition_has_required_public_artifacts(source_dir):
                continue
            target_dir = candidate_editions_root / source_dir.name
            correction_dir = _gaza_pages_correction_only_edition_dir(pages_repo, source_dir.name)
            if not target_dir.exists() or (
                correction_dir is not None
                and not _gaza_edition_dirs_byte_equal(target_dir, correction_dir)
            ):
                if target_dir.exists():
                    shutil.rmtree(target_dir)
                target_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source_dir, target_dir)
    pages_status_root = pages_repo / "gaza" / "status" / "no-updates"
    if pages_status_root.exists():
        candidate_status_root = candidate_site_root / "gaza" / "status" / "no-updates"
        candidate_status_root.mkdir(parents=True, exist_ok=True)
        for source_file in sorted(path for path in pages_status_root.glob("*.json") if path.is_file()):
            if max_public_date and source_file.stem > max_public_date:
                continue
            target_file = candidate_status_root / source_file.name
            if not target_file.exists():
                shutil.copy2(source_file, target_file)


def _gaza_audio_publication_staged(
    candidate_site_root: Path,
    pages_repo: Path,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> bool:
    candidate_dates = _gaza_public_surface_date_sets(candidate_site_root)
    pages_dates = _gaza_public_surface_date_sets(pages_repo)
    audio_surfaces = ("gaza/audio/index.html", "gaza/audio/podcast.xml", "gaza/podcast.xml")
    candidate_audio_dates = set().union(*(candidate_dates.get(surface, set()) for surface in audio_surfaces))
    if any(date_text in candidate_audio_dates for date_text in gaza_publication_dates):
        return True
    pages_audio_dates = set().union(*(pages_dates.get(surface, set()) for surface in audio_surfaces))
    return bool(candidate_audio_dates - pages_audio_dates)


def _preserve_gaza_pages_audio_history_for_candidate(
    candidate_site_root: Path,
    pages_repo: Path,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> None:
    pages_gaza_root = pages_repo / "gaza"
    pages_audio_root = pages_gaza_root / "audio"
    if not pages_audio_root.exists():
        return
    if _gaza_audio_publication_staged(
        candidate_site_root,
        pages_repo,
        gaza_publication_dates=gaza_publication_dates,
    ):
        return
    candidate_audio_root = candidate_site_root / "gaza" / "audio"
    for source in sorted(path for path in pages_audio_root.rglob("*") if path.is_file()):
        target = candidate_audio_root / source.relative_to(pages_audio_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    pages_root_podcast = pages_gaza_root / "podcast.xml"
    if pages_root_podcast.exists() and pages_root_podcast.is_file():
        candidate_root_podcast = candidate_site_root / "gaza" / "podcast.xml"
        candidate_root_podcast.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pages_root_podcast, candidate_root_podcast)


def _render_gaza_public_history_surfaces_for_candidate(
    candidate_site_root: Path,
    pages_repo: Path,
    *,
    max_public_date: str | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
) -> None:
    gaza_root = candidate_site_root / "gaza"
    gaza_root.mkdir(parents=True, exist_ok=True)
    edition_dates = discover_public_edition_dates(
        candidate_site_root,
        "gaza",
        max_edition_date=max_public_date,
        pages_repo=pages_repo,
        gaza_publication_dates=gaza_publication_dates,
    )
    latest = edition_dates[0] if edition_dates else (max_public_date or "")
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date=latest,
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    gaza_catchups = discover_gaza_historical_catchups(
        candidate_site_root,
        pages_repo=pages_repo,
        max_public_date=max_public_date,
    )
    (gaza_root / "index.html").write_text(
        render_dispatch_index_for_dates(
            dispatch,
            edition_dates,
            candidate_site_root,
            gaza_catchups=gaza_catchups,
            gaza_publication_dates=gaza_publication_dates,
            pages_repo=pages_repo,
        ),
        encoding="utf-8",
    )
    (gaza_root / "archive.html").write_text(
        render_archive_for_dates(
            dispatch,
            edition_dates,
            candidate_site_root,
            gaza_catchups=gaza_catchups,
            gaza_publication_dates=gaza_publication_dates,
            pages_repo=pages_repo,
        ),
        encoding="utf-8",
    )
    (gaza_root / "rss.xml").write_text(
        render_rss_for_dates(
            dispatch,
            edition_dates,
            candidate_site_root,
            gaza_catchups=gaza_catchups,
            gaza_publication_dates=gaza_publication_dates,
            pages_repo=pages_repo,
        ),
        encoding="utf-8",
    )
    if (
        latest
        and latest in gaza_publication_dates
        and _gaza_public_edition_is_listable(
            candidate_site_root,
            latest,
            pages_repo,
            gaza_publication_dates=gaza_publication_dates,
        )
    ):
        _gaza_aggregate_render_from_pages_history(
            candidate_site_root,
            dispatch,
            latest,
            pages_repo,
            dry_run=False,
            wrote=[],
        )


def _materialize_gaza_dry_run_validation_site(
    site_root: Path,
    pages_repo: Path,
    temp_root: Path,
    *,
    max_public_date: str | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
) -> Path:
    candidate_site_root = temp_root / "output" / "site"
    if site_root.exists():
        shutil.copytree(site_root, candidate_site_root, dirs_exist_ok=True)
    else:
        candidate_site_root.mkdir(parents=True, exist_ok=True)
    _copy_missing_gaza_pages_public_records(
        candidate_site_root,
        pages_repo,
        max_public_date=max_public_date,
    )
    _preserve_gaza_pages_audio_history_for_candidate(
        candidate_site_root,
        pages_repo,
        gaza_publication_dates=gaza_publication_dates,
    )
    _render_gaza_public_history_surfaces_for_candidate(
        candidate_site_root,
        pages_repo,
        max_public_date=max_public_date,
        gaza_publication_dates=gaza_publication_dates,
    )
    return candidate_site_root


def _gaza_no_update_publish_source_files(site_root: Path, expect_date: str | None) -> tuple[list[Path], list[str]]:
    errors: list[str] = []
    if not expect_date or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(expect_date)):
        return [], ["--expect-date YYYY-MM-DD is required for Gaza no-update publishing"]
    required_rel_paths = [
        Path("gaza/index.html"),
        Path("gaza/archive.html"),
        Path("gaza/status/no-updates") / f"{expect_date}.json",
    ]
    source_paths = [site_root / rel_path for rel_path in required_rel_paths]
    for source in source_paths:
        if not source.exists() or not source.is_file():
            errors.append(f"required Gaza no-update publish artifact is missing: {source}")
    status_path = source_paths[-1]
    if status_path.exists() and status_path.is_file():
        try:
            payload = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Gaza no-update status JSON is unreadable: {status_path}: {exc}")
        else:
            if not isinstance(payload, dict):
                errors.append(f"Gaza no-update status JSON must be an object: {status_path}")
            else:
                if payload.get("date") != expect_date:
                    errors.append(
                        f"Gaza no-update status date mismatch: expected {expect_date}; "
                        f"found {payload.get('date')!r}"
                    )
                if payload.get("classification") != GAZA_NO_UPDATE_CLASSIFICATION:
                    errors.append("Gaza no-update status classification is not a public no-update outcome")
                if payload.get("public_story_count") not in (0, "0"):
                    errors.append("Gaza no-update status must have public_story_count=0")
                if payload.get("run_completed_successfully") is not True:
                    errors.append("Gaza no-update status must prove the daily run completed successfully")
                if not str(payload.get("run_manifest_path") or "").strip():
                    errors.append("Gaza no-update status is missing run_manifest_path")
                if not str(payload.get("collection_report_path") or "").strip():
                    errors.append("Gaza no-update status is missing collection_report_path")
    return source_paths if not errors else [], errors


def collect_public_site_files(
    site_root: Path,
    only_dispatches: tuple[str, ...] = (),
    public_max_dates: dict[str, str] | None = None,
    skip_diagnostics: list[dict[str, Any]] | None = None,
    artifact_family: str | None = None,
    expect_date: str | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
    pages_repo: Path | None = None,
) -> list[Path]:
    if not site_root.exists():
        return []
    public_max_dates = public_max_dates or {}
    if artifact_family == "no-update":
        files, errors = _gaza_no_update_publish_source_files(site_root, expect_date)
        return [] if errors else sorted(files)
    files = []
    food_line_reported: set[str] = set()
    gaza_only_publish = tuple(only_dispatches) == ("gaza",)
    for path in site_root.rglob("*"):
        if not path.is_file():
            continue
        relative_parts = path.relative_to(site_root).parts
        if gaza_only_publish:
            if not relative_parts or relative_parts[0] != "gaza":
                continue
        elif only_dispatches and relative_parts and relative_parts[0] in DISPATCH_LABELS and relative_parts[0] not in only_dispatches:
            continue
        if (
            gaza_only_publish
            and artifact_family != "no-update"
            and expect_date
            and Path(*relative_parts) == Path("gaza") / "status" / "no-updates" / f"{expect_date}.json"
        ):
            continue
        if len(relative_parts) >= 4 and relative_parts[0] in {"gaza", "cascadia", "american-pressure", "food-line", CARE_LINE_DISPATCH_SLUG} and relative_parts[1] == "editions":
            slug = relative_parts[0]
            edition_date = relative_parts[2]
            max_public_date = public_max_dates.get(slug)
            if max_public_date and edition_date > max_public_date:
                continue
            if slug == "gaza":
                listable = _gaza_public_edition_is_listable(
                    site_root,
                    edition_date,
                    pages_repo=pages_repo,
                    gaza_publication_dates=gaza_publication_dates,
                )
            else:
                listable = public_edition_is_listable(site_root, slug, edition_date)
            if not listable:
                if slug == "food-line" and skip_diagnostics is not None and edition_date not in food_line_reported:
                    skip_diagnostics.append(_food_line_public_edition_listability_report(site_root, edition_date))
                    food_line_reported.add(edition_date)
                continue
        files.append(path)
    return sorted(files)


def validate_pages_publish(
    root: Path,
    site_root: Path,
    pages_repo: Path,
    require_git: bool = True,
    expect_date: str | None = None,
    expect_dispatches: tuple[str, ...] = (),
    only_dispatches: tuple[str, ...] = (),
    artifact_family: str | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    planning_mode = not require_git
    root = root.resolve()
    site_root = site_root.resolve()
    pages_repo = pages_repo.resolve()
    if not pages_repo.exists():
        errors.append(f"pages repo path does not exist: {pages_repo}")
    elif not pages_repo.is_dir():
        errors.append(f"pages repo path is not a directory: {pages_repo}")
    elif require_git and not (pages_repo / ".git").is_dir():
        errors.append(f"pages repo path is not a git repository: {pages_repo}")
    elif not (pages_repo / ".git").is_dir():
        warnings.append(f"pages repo path is not a git repository yet: {pages_repo}")
    if pages_repo == root:
        errors.append("pages repo path must not be the project root")
    if site_root.exists() and is_relative_to(pages_repo, site_root):
        errors.append("pages repo path must not be inside output/site")
    if not (site_root / "index.html").exists() and not planning_mode:
        errors.append(f"public site index does not exist: {site_root / 'index.html'}")
    dispatches_to_check = () if artifact_family == "no-update" else _expected_dispatches_for_date_checks(expect_date, expect_dispatches, only_dispatches)
    if ((not only_dispatches) or ("gaza" in only_dispatches)) and not planning_mode:
        if not (site_root / "gaza" / "archive.html").exists():
            errors.append(f"Gaza archive does not exist: {site_root / 'gaza' / 'archive.html'}")
        errors.extend(
            validate_gaza_public_link_consistency(
                site_root,
                pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            )
        )
    if ((not only_dispatches) or (CARE_LINE_DISPATCH_SLUG in only_dispatches)) and not planning_mode:
        if not (site_root / CARE_LINE_DISPATCH_SLUG / "archive.html").exists():
            errors.append(f"Care Line archive does not exist: {site_root / CARE_LINE_DISPATCH_SLUG / 'archive.html'}")
    if ((not only_dispatches) or ("american-pressure" in only_dispatches)) and not planning_mode:
        if not (site_root / "american-pressure" / "archive.html").exists():
            errors.append(f"American Pressure archive does not exist: {site_root / 'american-pressure' / 'archive.html'}")
    if ("food-line" in only_dispatches or "food-line" in expect_dispatches) and not planning_mode:
        if not (site_root / "food-line" / "archive.html").exists():
            errors.append(f"Food Line archive does not exist: {site_root / 'food-line' / 'archive.html'}")
    detail_files = public_site_contains_detail_artifacts(site_root)
    if detail_files:
        errors.append(f"paid/detail artifacts are present in public output: {', '.join(detail_files)}")
    blocked_public_text = public_site_contains_blocked_public_text(site_root)
    if blocked_public_text:
        errors.append(f"blocked private artifact names are present in public output: {', '.join(blocked_public_text)}")
    if expect_date:
        for dispatch_slug in dispatches_to_check:
            source_edition = site_root / dispatch_slug / "editions" / expect_date
            dispatch_edition = root / "output" / "dispatches" / dispatch_slug / "editions" / expect_date
            if not source_edition.exists() and dispatch_edition.exists():
                continue
            if planning_mode:
                continue
            if not source_edition.exists():
                label = DISPATCH_LABELS.get(dispatch_slug, dispatch_slug)
                errors.append(f"expected {label} edition missing: {expect_date}")
            elif source_edition.exists() and not (source_edition / "index.html").exists():
                label = DISPATCH_LABELS.get(dispatch_slug, dispatch_slug)
                errors.append(f"expected {label} edition exists but index is missing: {source_edition / 'index.html'}")
            elif dispatch_slug == CARE_LINE_DISPATCH_SLUG and not public_edition_is_listable(site_root, dispatch_slug, expect_date):
                label = DISPATCH_LABELS.get(dispatch_slug, dispatch_slug)
                errors.append(f"expected generated {label} edition is not listable: {expect_date}")
    cname = pages_repo / "CNAME"
    if cname.exists() and cname.read_text(encoding="utf-8").strip() != CNAME_VALUE:
        errors.append(f"CNAME value is not correct in {cname}")
    return errors, warnings


def copy_public_site_to_pages(
    site_root: Path,
    pages_repo: Path,
    dry_run: bool,
    only_dispatches: tuple[str, ...] = (),
    public_max_dates: dict[str, str] | None = None,
    skip_diagnostics: list[dict[str, Any]] | None = None,
    exclude_shared_release_surfaces: bool = False,
    expect_date: str | None = None,
    artifact_family: str | None = None,
    gaza_publication_dates: tuple[str, ...] = (),
) -> tuple[list[str], list[str]]:
    copied: list[str] = []
    skipped = [
        "output/paid/",
        "output/detail/",
        "data/",
        "backups/",
        "source Python files",
        "tests/",
        ".venv/",
        "__pycache__/",
        ".pytest_cache/",
        f"{pages_repo / '.git'}",
    ]
    gaza_only_publish = tuple(only_dispatches) == ("gaza",)
    pages_flash_briefing = pages_repo / "gaza" / "flash-briefing.json"
    preserve_gaza_flash_briefing = (
        gaza_only_publish
        and pages_flash_briefing.is_file()
        and not _gaza_audio_publication_staged(
            site_root,
            pages_repo,
            gaza_publication_dates=gaza_publication_dates,
        )
    )
    for source in collect_public_site_files(
        site_root,
        only_dispatches=only_dispatches,
        public_max_dates=public_max_dates,
        skip_diagnostics=skip_diagnostics,
        artifact_family=artifact_family,
        expect_date=expect_date,
        gaza_publication_dates=gaza_publication_dates,
        pages_repo=pages_repo,
    ):
        target = pages_repo / source.relative_to(site_root)
        relative = source.relative_to(site_root).as_posix()
        if exclude_shared_release_surfaces and (relative == "index.html" or relative.startswith("dispatches/")):
            skipped.append(f"shared release surface owned by inventory refresh: {target}")
            continue
        if preserve_gaza_flash_briefing and relative == "gaza/flash-briefing.json":
            skipped.append(f"preserved Pages-owned Gaza flash briefing without new audio: {target}")
            continue
        if tuple(only_dispatches) == (CARE_LINE_DISPATCH_SLUG,):
            in_signal_scope = relative in {"signals/feed.xml", "care-line/signals/feed.xml"} or relative.startswith("events/")
            in_release_surface_scope = bool(expect_date) and relative in {
                "care-line/index.html",
                "care-line/archive.html",
                "care-line/rss.xml",
            }
            in_expected_edition_scope = bool(expect_date) and relative.startswith(
                f"care-line/editions/{expect_date}/"
            )
            if not (in_signal_scope or in_release_surface_scope or in_expected_edition_scope):
                skipped.append(f"out-of-scope Care Line artifact: {target}")
                continue
        if (
            tuple(only_dispatches) == (CARE_LINE_DISPATCH_SLUG,)
            and target.exists()
            and source.suffix.lower() in {".html", ".xml", ".json", ".txt", ".css"}
            and source.read_text(encoding="utf-8") .replace("\r\n", "\n")
            == target.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        ):
            skipped.append(f"unchanged Care Line public artifact: {target}")
            continue
        if (
            tuple(only_dispatches) == (CARE_LINE_DISPATCH_SLUG,)
            and target.exists()
            and source.suffix.lower() not in {".html", ".xml", ".json", ".txt", ".css"}
            and source.read_bytes() == target.read_bytes()
        ):
            skipped.append(f"unchanged Care Line binary artifact: {target}")
            continue
        copied.append(str(target))
        if dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    if not gaza_only_publish and tuple(only_dispatches) != (CARE_LINE_DISPATCH_SLUG,):
        cname = pages_repo / "CNAME"
        copied.append(str(cname))
        if not dry_run:
            cname.write_text(f"{CNAME_VALUE}\n", encoding="utf-8")
    return copied, skipped


def refresh_shared_release_surfaces_from_pages_inventory(
    pages_repo: Path,
    *,
    dry_run: bool,
    target_dispatch: str = "gaza",
) -> dict[str, Any]:
    homepage_path = pages_repo / "index.html"
    directory_path = pages_repo / "dispatches" / "index.html"
    if not homepage_path.exists():
        return {
            "ok": True,
            "refreshed": False,
            "target_dispatch": target_dispatch,
            "message": f"shared homepage refresh skipped; missing homepage template: {homepage_path}",
        }
    template_html = homepage_path.read_text(encoding="utf-8")
    if target_dispatch == "gaza" and not all(
        marker in template_html
        for marker in ("edition-card--gaza", "dispatch-card--featured", "Dispatches From Gaza")
    ):
        return {
            "ok": True,
            "refreshed": False,
            "target_dispatch": target_dispatch,
            "message": "shared homepage refresh skipped; template has no refreshable Gaza card",
        }
    releases = discover_public_releases(pages_repo, verify_root=pages_repo, homepage_html=template_html)
    current_desk = select_current_desk_by_slug(releases)
    latest = select_effective_latest(releases)
    release = current_desk.get(target_dispatch) or latest.get(target_dispatch)
    if release is None:
        return {
            "ok": False,
            "refreshed": False,
            "target_dispatch": target_dispatch,
            "message": f"no eligible public release found for {target_dispatch} in Pages inventory",
        }
    if not directory_path.exists():
        return {
            "ok": False,
            "refreshed": False,
            "target_dispatch": target_dispatch,
            "changed_surfaces": [],
            "message": f"shared release-surface refresh blocked; missing dispatch directory template: {directory_path}",
        }
    refreshed_html = annotate_shared_public_state(
        render_sitewide_homepage_from_template(template_html, release),
        pages_repo,
    )
    directory_html = directory_path.read_text(encoding="utf-8")
    refreshed_directory_html = annotate_shared_public_state(
        render_dispatch_directory_from_releases(
            directory_html,
            current_desk,
            target_dispatch=target_dispatch,
        ),
        pages_repo,
    )
    about_path = pages_repo / "about" / "index.html"
    about_html = about_path.read_text(encoding="utf-8") if about_path.exists() else ""
    refreshed_about_html = render_about_from_public_inventory(about_html, pages_repo) if about_html else ""
    changed_surfaces: list[str] = []
    if refreshed_html != template_html:
        changed_surfaces.append("index.html")
    if refreshed_directory_html != directory_html:
        changed_surfaces.append("dispatches/index.html")
    if about_html and refreshed_about_html != about_html:
        changed_surfaces.append("about/index.html")
    if not dry_run:
        if "index.html" in changed_surfaces:
            homepage_path.write_text(refreshed_html, encoding="utf-8")
        if "dispatches/index.html" in changed_surfaces:
            directory_path.write_text(refreshed_directory_html, encoding="utf-8")
        if "about/index.html" in changed_surfaces:
            about_path.write_text(refreshed_about_html, encoding="utf-8")
    return {
        "ok": True,
        "refreshed": bool(changed_surfaces),
        "target_dispatch": target_dispatch,
        "changed_surfaces": changed_surfaces,
        "public_url": release.public_url,
        "edition_date": release.edition_date,
        "title": release.title,
        "source_count": release.source_count,
        "message": "shared release surfaces refreshed from Pages inventory",
    }


def refresh_shared_homepage_from_pages_inventory(
    pages_repo: Path,
    *,
    dry_run: bool,
    target_dispatch: str = "gaza",
) -> dict[str, Any]:
    """Compatibility wrapper for callers transitioning to shared release surfaces."""
    return refresh_shared_release_surfaces_from_pages_inventory(
        pages_repo,
        dry_run=dry_run,
        target_dispatch=target_dispatch,
    )


def remove_non_publishable_pages_editions(site_root: Path, pages_repo: Path, dry_run: bool) -> list[dict[str, str]]:
    # Food Line Pages editions are an immutable public history.  The current
    # approved-proposal release path uses the guarded exact-delta sync helper,
    # which has no deletion plan.  Keep the legacy generic cleanup from
    # interpreting older Food Line manifests as transitional and deleting
    # already-published history when the source checkout is incomplete.
    tracked_slugs = ("cascadia", CARE_LINE_DISPATCH_SLUG)
    if not any((pages_repo / slug / "editions").exists() for slug in tracked_slugs):
        return []
    removed: list[dict[str, str]] = []
    for slug in tracked_slugs:
        editions_root = pages_repo / slug / "editions"
        if not editions_root.exists():
            continue
        for edition_dir in sorted(editions_root.iterdir()):
            if not edition_dir.is_dir() or len(edition_dir.name) != 10:
                continue
            source_edition_dir = site_root / slug / "editions" / edition_dir.name
            if source_edition_dir.exists():
                if public_edition_is_listable(site_root, slug, edition_dir.name):
                    continue
            elif public_edition_is_listable(pages_repo, slug, edition_dir.name):
                continue
            removed.append(
                {
                    "dispatch": slug,
                    "edition_date": edition_dir.name,
                    "path": str(edition_dir),
                    "reason": f"non_publishable_or_transitional_{slug}_edition",
                }
            )
            if not dry_run:
                shutil.rmtree(edition_dir)
    return removed


def remove_pages_editions_above_date(
    pages_repo: Path, slug: str, max_edition_date: str | None, dry_run: bool
) -> list[dict[str, str]]:
    if not max_edition_date:
        return []
    editions_root = pages_repo / slug / "editions"
    if not editions_root.exists():
        return []
    removed: list[dict[str, str]] = []
    for edition_dir in sorted(editions_root.iterdir()):
        if not edition_dir.is_dir() or len(edition_dir.name) != 10:
            continue
        if edition_dir.name <= max_edition_date:
            continue
        removed.append(
            {
                "dispatch": slug,
                "edition_date": edition_dir.name,
                "path": str(edition_dir),
                "reason": f"edition_date_above_max_public_date_{max_edition_date}",
            }
        )
        if not dry_run:
            shutil.rmtree(edition_dir)
    return removed


def remove_pages_path(path: Path, dry_run: bool) -> list[str]:
    if not path.exists():
        return []
    removed = [str(path)]
    if not dry_run:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    return removed


def list_nested_duplicate_dispatch_paths(root: Path) -> list[str]:
    return [str(root / slug / slug) for slug in ONLY_DISPATCH_CHOICES if (root / slug / slug).exists()]


def remove_stale_cascadia_pages_artifacts(site_root: Path, pages_repo: Path, dry_run: bool) -> list[str]:
    removed: list[str] = []
    removed.extend(remove_pages_path(pages_repo / "cascadia" / "map", dry_run))
    source_editions_root = site_root / "cascadia" / "editions"
    if source_editions_root.exists():
        for edition_dir in sorted(source_editions_root.iterdir()):
            if not edition_dir.is_dir() or len(edition_dir.name) != 10:
                continue
            for name in ("map.html", "source_table.html", "map_data.json", "artifact_validation.json", "artifact_validation.md"):
                removed.extend(remove_pages_path(pages_repo / "cascadia" / "editions" / edition_dir.name / name, dry_run))
    return removed


def remove_nested_duplicate_dispatch_paths(root: Path, dry_run: bool) -> list[str]:
    removed: list[str] = []
    for nested_root_text in list_nested_duplicate_dispatch_paths(root):
        removed.extend(remove_pages_path(Path(nested_root_text), dry_run))
    return removed


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    cwd = cwd.resolve()
    return subprocess.run(
        ["git", "-c", f"safe.directory={cwd}", *args],
        cwd=str(cwd),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def git_stdout(args: list[str], cwd: Path) -> str | None:
    result = run_git(args, cwd)
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def git_ref_exists(ref: str, cwd: Path) -> bool:
    return run_git(["show-ref", "--verify", "--quiet", ref], cwd).returncode == 0


def manual_push_command(pages_repo: Path, pages_branch: str) -> str:
    return f'cd "{pages_repo}"\ngit status\ngit push origin {pages_branch}'


def pages_sync_repair_message(pages_repo: Path, pages_branch: str) -> str:
    return (
        f"pages_repo_not_synced_with_origin: reset the Pages checkout at {pages_repo} to origin/{pages_branch} "
        "before publishing. Do not run git pull --rebase blindly. Abort any active rebase if present, fetch origin, "
        f"reset the Pages checkout to origin/{pages_branch}, then rerun the publish/copy step for only the intended product/date."
    )


def _git_porcelain_paths(pages_repo: Path) -> list[str]:
    if _pages_repo_is_fake_worktree(pages_repo):
        return _lightweight_git_porcelain_paths(pages_repo)
    status = run_git(["status", "--porcelain=v1", "--untracked-files=all"], pages_repo)
    if status.returncode != 0:
        raise RuntimeError(status.stderr.strip() or status.stdout.strip() or "git status failed")
    paths: list[str] = []
    for line in status.stdout.splitlines():
        line = line.rstrip()
        if not line:
            continue
        path = line[3:] if len(line) > 3 else line
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path)
    return paths


def _pages_repo_active_operation_markers(pages_repo: Path) -> list[str]:
    markers: list[str] = []
    for marker in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        marker_path = git_stdout(["rev-parse", "--git-path", marker], pages_repo)
        if marker_path and Path(marker_path).exists():
            markers.append(marker)
    return markers


def _pages_repo_uses_lightweight_git(pages_repo: Path) -> bool:
    git_dir = pages_repo / ".git"
    return git_dir.is_dir() and not (git_dir / "objects").exists()


def _pages_repo_is_fake_worktree(pages_repo: Path) -> bool:
    if not _pages_repo_uses_lightweight_git(pages_repo):
        return False
    toplevel = git_stdout(["rev-parse", "--show-toplevel"], pages_repo)
    if not toplevel:
        return True
    try:
        return Path(toplevel).resolve() != pages_repo.resolve()
    except OSError:
        return True


def _lightweight_git_dir(pages_repo: Path) -> Path:
    return pages_repo / ".git"


def _lightweight_git_snapshot_path(pages_repo: Path) -> Path:
    return _lightweight_git_dir(pages_repo) / "bluefern-lightweight-snapshot.json"


def _lightweight_git_file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _lightweight_git_snapshot_entries(pages_repo: Path) -> dict[str, str]:
    git_dir = _lightweight_git_dir(pages_repo)
    entries: dict[str, str] = {}
    for path in pages_repo.rglob("*"):
        if not path.is_file():
            continue
        if git_dir in path.parents:
            continue
        if path.name == ".keep" or path.name.startswith("."):
            continue
        entries[path.relative_to(pages_repo).as_posix()] = _lightweight_git_file_hash(path)
    return entries


def _lightweight_git_load_snapshot(pages_repo: Path) -> dict[str, str] | None:
    snapshot_path = _lightweight_git_snapshot_path(pages_repo)
    if not snapshot_path.exists():
        return None
    try:
        data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    snapshot: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str):
            snapshot[key] = value
    return snapshot


def _lightweight_git_write_snapshot(pages_repo: Path, snapshot: dict[str, str]) -> None:
    snapshot_path = _lightweight_git_snapshot_path(pages_repo)
    snapshot_path.write_text(json.dumps(snapshot, sort_keys=True, indent=2), encoding="utf-8")


def _lightweight_git_record_snapshot_if_missing(pages_repo: Path) -> None:
    if _lightweight_git_snapshot_path(pages_repo).exists():
        return
    _lightweight_git_write_snapshot(pages_repo, _lightweight_git_snapshot_entries(pages_repo))


def _lightweight_git_head_ref(pages_repo: Path) -> str | None:
    head_path = _lightweight_git_dir(pages_repo) / "HEAD"
    if not head_path.exists():
        return None
    head_text = head_path.read_text(encoding="utf-8").strip()
    if head_text.startswith("ref: "):
        return head_text.removeprefix("ref: ").strip()
    return None


def _lightweight_git_current_branch(pages_repo: Path) -> str | None:
    head_ref = _lightweight_git_head_ref(pages_repo)
    if not head_ref:
        return None
    prefix = "refs/heads/"
    if head_ref.startswith(prefix):
        return head_ref.removeprefix(prefix)
    return None


def _lightweight_git_read_ref(pages_repo: Path, ref: str) -> str | None:
    ref_path = _lightweight_git_dir(pages_repo) / ref
    if not ref_path.exists():
        return None
    return ref_path.read_text(encoding="utf-8").strip() or None


def _lightweight_git_write_ref(pages_repo: Path, ref: str, value: str) -> None:
    ref_path = _lightweight_git_dir(pages_repo) / ref
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    ref_path.write_text(f"{value}\n", encoding="utf-8")


def _lightweight_git_set_branch(pages_repo: Path, branch: str) -> bool:
    git_dir = _lightweight_git_dir(pages_repo)
    current_branch = _lightweight_git_current_branch(pages_repo)
    current_ref = f"refs/heads/{current_branch}" if current_branch else None
    target_ref = f"refs/heads/{branch}"
    if current_ref and not (_lightweight_git_dir(pages_repo) / target_ref).exists():
        current_value = _lightweight_git_read_ref(pages_repo, current_ref) or "fake-main-commit"
        _lightweight_git_write_ref(pages_repo, target_ref, current_value)
    elif not (_lightweight_git_dir(pages_repo) / target_ref).exists():
        _lightweight_git_write_ref(pages_repo, target_ref, "fake-main-commit")
    (git_dir / "HEAD").write_text(f"ref: {target_ref}\n", encoding="utf-8")
    return current_branch != branch


def _lightweight_git_porcelain_paths(pages_repo: Path) -> list[str]:
    baseline = _lightweight_git_load_snapshot(pages_repo)
    current = _lightweight_git_snapshot_entries(pages_repo)
    if baseline is None:
        _lightweight_git_write_snapshot(pages_repo, current)
        return []
    changed_paths = {rel_path for rel_path in set(baseline) ^ set(current)}
    for rel_path in set(baseline) & set(current):
        if baseline[rel_path] != current[rel_path]:
            changed_paths.add(rel_path)
    return sorted(changed_paths)


def _ensure_pages_branch_lightweight(pages_repo: Path, pages_branch: str, dry_run: bool) -> dict[str, Any]:
    current_branch = _lightweight_git_current_branch(pages_repo)
    _lightweight_git_record_snapshot_if_missing(pages_repo)
    result: dict[str, Any] = {
        "current_branch": current_branch,
        "target_pages_branch": pages_branch,
        "checked_out_branch": current_branch if dry_run else None,
        "fetch_attempted": False,
        "fetched": False,
        "created_pages_branch": False,
        "warnings": [],
        "errors": [],
    }
    if dry_run:
        return result
    result["checked_out_branch"] = pages_branch
    result["created_pages_branch"] = _lightweight_git_set_branch(pages_repo, pages_branch)
    return result


def _pages_repo_sync_relation(pages_repo: Path, pages_branch: str) -> str:
    local = git_stdout(["rev-parse", "HEAD"], pages_repo)
    remote = git_stdout(["rev-parse", f"origin/{pages_branch}"], pages_repo)
    if not local or not remote:
        return "unknown"
    if local == remote:
        return "synced"
    local_ancestor = run_git(["merge-base", "--is-ancestor", "HEAD", f"origin/{pages_branch}"], pages_repo)
    if local_ancestor.returncode == 0:
        return "behind"
    remote_ancestor = run_git(["merge-base", "--is-ancestor", f"origin/{pages_branch}", "HEAD"], pages_repo)
    if remote_ancestor.returncode == 0:
        return "ahead"
    return "diverged"


def ensure_pages_branch(pages_repo: Path, pages_branch: str, dry_run: bool, lightweight_git: bool = False) -> dict[str, Any]:
    current_branch = _lightweight_git_current_branch(pages_repo) if lightweight_git else git_stdout(["branch", "--show-current"], pages_repo) or None
    result: dict[str, Any] = {
        "current_branch": current_branch,
        "target_pages_branch": pages_branch,
        "checked_out_branch": current_branch if dry_run else None,
        "fetch_attempted": False,
        "fetched": False,
        "created_pages_branch": False,
        "warnings": [],
        "errors": [],
    }
    if dry_run:
        return result

    if lightweight_git:
        return _ensure_pages_branch_lightweight(pages_repo, pages_branch, dry_run)

    active_markers = _pages_repo_active_operation_markers(pages_repo)
    if active_markers:
        result["errors"].append(
            f"pages_repo_has_active_rebase_or_merge_state: active git state detected ({', '.join(active_markers)}); "
            "abort the rebase/merge/cherry-pick before publishing."
        )
        return result

    remotes = git_stdout(["remote"], pages_repo) or ""
    has_origin = "origin" in remotes.split()
    try:
        dirty_paths = _git_porcelain_paths(pages_repo)
    except RuntimeError as exc:
        result["errors"].append(str(exc))
        return result
    if dirty_paths and has_origin:
        result["errors"].append(
            f"{pages_sync_repair_message(pages_repo, pages_branch)} Uncommitted Pages worktree changes detected: {', '.join(dirty_paths[:10])}"
        )
        return result
    if has_origin:
        result["fetch_attempted"] = True
        fetch = run_git(["fetch", "origin", pages_branch], pages_repo)
        result["fetched"] = fetch.returncode == 0
        if fetch.returncode != 0:
            result["warnings"].append(fetch.stderr.strip() or fetch.stdout.strip() or "git fetch origin failed; continuing with local refs")

    local_ref = f"refs/heads/{pages_branch}"
    remote_ref = f"refs/remotes/origin/{pages_branch}"
    if git_ref_exists(local_ref, pages_repo):
        checkout = run_git(["checkout", pages_branch], pages_repo)
    elif git_ref_exists(remote_ref, pages_repo):
        checkout = run_git(["checkout", "-b", pages_branch, "--track", f"origin/{pages_branch}"], pages_repo)
        result["created_pages_branch"] = checkout.returncode == 0
    else:
        checkout = run_git(["checkout", "-b", pages_branch], pages_repo)
        result["created_pages_branch"] = checkout.returncode == 0
        if checkout.returncode == 0:
            result["warnings"].append(f"{pages_branch} did not exist locally or at origin; created it from the current Pages repo worktree.")
    if checkout.returncode != 0:
        result["errors"].append(checkout.stderr.strip() or checkout.stdout.strip() or f"could not checkout {pages_branch}")
        return result
    result["checked_out_branch"] = git_stdout(["branch", "--show-current"], pages_repo) or pages_branch

    if remotes:
        fetch = run_git(["fetch", "origin", pages_branch], pages_repo)
        result["fetch_attempted"] = True
        result["fetched"] = result["fetched"] or fetch.returncode == 0
        if fetch.returncode != 0:
            result["warnings"].append(fetch.stderr.strip() or fetch.stdout.strip() or f"git fetch origin {pages_branch} failed")
            return result
        relation = _pages_repo_sync_relation(pages_repo, pages_branch)
        if relation != "synced":
            result["errors"].append(
                f"{pages_sync_repair_message(pages_repo, pages_branch)} local HEAD is {relation} origin/{pages_branch}."
            )
            return result

    return result


def validate_pages_repo_after_copy(
    pages_repo: Path,
    site_root: Path,
    expect_date: str | None,
    expect_dispatches: tuple[str, ...] = (),
    only_dispatches: tuple[str, ...] = (),
    previous_care_line_history: dict[str, set[str]] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not (pages_repo / ".git").exists():
        errors.append(f".git was not preserved in Pages repo: {pages_repo / '.git'}")
    cname = pages_repo / "CNAME"
    if not cname.exists() or cname.read_text(encoding="utf-8").strip() != CNAME_VALUE:
        errors.append(f"CNAME does not contain {CNAME_VALUE}")
    if not (pages_repo / "index.html").exists():
        errors.append(f"Pages repo index does not exist: {pages_repo / 'index.html'}")
    if (not only_dispatches) or ("gaza" in only_dispatches):
        if not (pages_repo / "gaza" / "archive.html").exists():
            errors.append(f"Pages repo Gaza archive does not exist: {pages_repo / 'gaza' / 'archive.html'}")
    if (not only_dispatches) or (CARE_LINE_DISPATCH_SLUG in only_dispatches):
        if not (pages_repo / CARE_LINE_DISPATCH_SLUG / "archive.html").exists():
            errors.append(f"Pages repo Care Line archive does not exist: {pages_repo / CARE_LINE_DISPATCH_SLUG / 'archive.html'}")
    if ("food-line" in only_dispatches) or ("food-line" in expect_dispatches):
        if not (pages_repo / "food-line" / "archive.html").exists():
            errors.append(f"Pages repo Food Line archive does not exist: {pages_repo / 'food-line' / 'archive.html'}")
    if (pages_repo / "detail").exists() or (pages_repo / "paid").exists():
        errors.append("paid/detail artifacts were copied into the Pages repo")
    blocked_text = public_site_contains_blocked_public_text(pages_repo)
    if blocked_text:
        errors.append(f"blocked private artifact names are present in Pages repo: {', '.join(blocked_text)}")
    dispatches_to_check = _expected_dispatches_for_date_checks(expect_date, expect_dispatches, only_dispatches)
    if expect_date:
        for dispatch_slug in ("gaza", "cascadia", "american-pressure", "food-line"):
            if dispatch_slug not in dispatches_to_check or not public_edition_is_listable(site_root, dispatch_slug, expect_date):
                continue
            label = DISPATCH_LABELS.get(dispatch_slug, dispatch_slug)
            if not (pages_repo / dispatch_slug / "editions" / expect_date / "index.html").exists():
                errors.append(f"expected {label} edition missing: {expect_date}")
        if CARE_LINE_DISPATCH_SLUG in dispatches_to_check:
            label = "Care Line"
            source_edition = site_root / CARE_LINE_DISPATCH_SLUG / "editions" / expect_date
            pages_edition = pages_repo / CARE_LINE_DISPATCH_SLUG / "editions" / expect_date
            required_names = [
                "index.html",
                "edition_manifest.json",
                "sources_manifest.json",
                "curation_manifest.json",
                "source_table.html",
                "claim_ledger.html",
            ]
            if not public_edition_is_listable(site_root, CARE_LINE_DISPATCH_SLUG, expect_date):
                errors.append(f"expected generated {label} edition is not listable: {expect_date}")
            elif not (pages_edition / "index.html").exists():
                errors.append(f"expected {label} edition missing: {expect_date}")
            else:
                if not public_edition_is_listable(pages_repo, CARE_LINE_DISPATCH_SLUG, expect_date):
                    errors.append(f"expected {label} edition is not listable after copy: {expect_date}")
                for name in required_names:
                    source_path = source_edition / name
                    target_path = pages_edition / name
                    if not source_path.exists():
                        errors.append(f"expected generated {label} edition file missing: {source_path}")
                    elif not target_path.exists():
                        errors.append(f"expected {label} edition file missing after copy: {target_path}")
                    elif source_path.read_bytes() != target_path.read_bytes():
                        errors.append(f"expected {label} edition file differs after copy: {target_path}")
        if "food-line" in dispatches_to_check and not public_edition_is_listable(site_root, "food-line", expect_date):
            if (pages_repo / "food-line" / "editions" / expect_date / "index.html").exists():
                errors.append(f"unexpected Food Line edition present for skipped day: {expect_date}")
        if CARE_LINE_DISPATCH_SLUG in dispatches_to_check:
            generated_history = _care_line_public_surface_date_sets(site_root)
            pages_history = _care_line_public_surface_date_sets(pages_repo)
            for surface in sorted(generated_history):
                source_path = site_root / surface
                target_path = pages_repo / surface
                if expect_date not in pages_history.get(surface, set()):
                    errors.append(f"expected Care Line edition missing from {surface}: {expect_date}")
                if source_path.exists() and target_path.exists() and source_path.read_bytes() != target_path.read_bytes():
                    errors.append(f"Care Line public surface differs after copy: {target_path}")
            if previous_care_line_history is not None:
                for surface, previous_dates in previous_care_line_history.items():
                    dropped_dates = sorted(previous_dates - pages_history.get(surface, set()), reverse=True)
                    if dropped_dates:
                        errors.append(
                            f"care-line public history shrink detected for {surface}: "
                            f"dropped_dates={', '.join(dropped_dates)}"
                        )
    return errors


def _git_status_changed_paths(pages_repo: Path) -> list[Path]:
    status_lines = _git_porcelain_paths(pages_repo)
    changed: list[Path] = []
    for line in status_lines:
        normalized = line.replace("\\", "/")
        if normalized.startswith(".git/"):
            continue
        changed.append(Path(normalized))
    return changed


def validate_pages_repo_copy_scope(
    pages_repo: Path,
    only_dispatches: tuple[str, ...],
    changed_paths: Sequence[str | Path] | None = None,
    *,
    allowed_shared_surface_changes: Sequence[str | Path] = (),
    enforce_shared_surface_authorization: bool = True,
    artifact_family: str | None = None,
    expect_date: str | None = None,
) -> list[str]:
    errors: list[str] = []
    pages_repo = pages_repo.resolve()
    allowed_dispatches = set(only_dispatches) if only_dispatches else set(ONLY_DISPATCH_CHOICES)
    gaza_only_publish = tuple(only_dispatches) == ("gaza",)
    if changed_paths is None:
        try:
            changed_paths = _git_status_changed_paths(pages_repo)
        except RuntimeError as exc:
            return [str(exc)]
    requested_shared_surfaces = {Path(str(path).replace("\\", "/")).as_posix() for path in allowed_shared_surface_changes}
    sanctioned_shared_surfaces = {"index.html", "dispatches/index.html", "about/index.html"}
    invalid_shared_surfaces = requested_shared_surfaces - sanctioned_shared_surfaces
    if invalid_shared_surfaces:
        errors.append(
            "invalid shared release-surface authorization: " + ", ".join(sorted(invalid_shared_surfaces))
        )
    allowed_shared_surfaces = requested_shared_surfaces & sanctioned_shared_surfaces
    no_update_allowed_paths: set[str] = set()
    if artifact_family == "no-update":
        if tuple(only_dispatches) != ("gaza",):
            errors.append("Gaza no-update publish scope requires --only-dispatch gaza")
        if not expect_date or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(expect_date)):
            errors.append("Gaza no-update publish scope requires --expect-date YYYY-MM-DD")
        else:
            no_update_allowed_paths = {
                "gaza/index.html",
                "gaza/archive.html",
                f"gaza/status/no-updates/{expect_date}.json",
            }
    for raw_path in changed_paths:
        candidate = Path(raw_path)
        if candidate.is_absolute():
            try:
                candidate = candidate.relative_to(pages_repo)
            except ValueError:
                candidate = Path(str(raw_path).replace("\\", "/"))
        rel_path = Path(str(candidate).replace("\\", "/"))
        top_level = rel_path.parts[0] if rel_path.parts else ""
        rel_text = rel_path.as_posix()
        if artifact_family == "no-update":
            if rel_text not in no_update_allowed_paths:
                errors.append(f"gaza_no_update_publish_scope_violation: unexpected publish changes in {rel_text}")
            continue
        if rel_text in allowed_shared_surfaces:
            continue
        if top_level == "dispatches":
            errors.append(f"pages_publish_unrelated_changes_detected: unexpected publish changes in {rel_text}")
            continue
        if gaza_only_publish:
            if top_level == "gaza":
                continue
            errors.append(f"gaza_publish_scope_violation: unexpected publish changes in {rel_text}")
            continue
        if len(rel_path.parts) >= 2 and rel_path.parts[0] in DISPATCH_LABELS and rel_path.parts[1] == rel_path.parts[0]:
            errors.append(f"nested duplicate dispatch path copied into the Pages repo: {rel_text}")
            continue
        if top_level in {"detail", "paid"}:
            errors.append(f"paid/detail artifacts were copied into the Pages repo: {rel_text}")
            continue
        if top_level in DISPATCH_LABELS and top_level not in allowed_dispatches:
            errors.append(f"pages_publish_unrelated_changes_detected: unexpected publish changes in {rel_text}")
            continue
        active_product_publish = bool(only_dispatches) and set(only_dispatches).issubset(set(ACTIVE_PRODUCTS))
        established_shared_path = rel_text == "CNAME" or top_level == "assets"
        if enforce_shared_surface_authorization and active_product_publish and top_level not in allowed_dispatches and not established_shared_path:
            errors.append(f"pages_publish_unrelated_changes_detected: unexpected publish changes in {rel_text}")
    return sorted(set(errors))


def validate_pages_copy_parity(
    root: Path,
    pages_repo: Path,
    expect_date: str | None,
    only_dispatches: tuple[str, ...] = (),
    site_root: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    site_root = site_root or (root / "output" / "site")
    if not expect_date:
        return errors
    gaza_files = [
        ("gaza/index.html", "gaza edition index"),
        ("gaza/archive.html", "gaza archive"),
        ("gaza/rss.xml", "gaza rss"),
    ]
    gaza_only_publish = tuple(only_dispatches) == ("gaza",)
    if not only_dispatches or "gaza" in only_dispatches or gaza_only_publish:
        for rel_path, label in gaza_files:
            source = site_root / rel_path
            target = pages_repo / rel_path
            if source.exists() and not target.exists():
                errors.append(f"pages copy mismatch: {label} missing for {expect_date}")
                continue
            if source.exists() and target.exists() and source.read_bytes() != target.read_bytes():
                errors.append(f"pages copy mismatch: {label} differs for {expect_date}")
            if target.exists() and expect_date not in target.read_text(encoding="utf-8", errors="replace") and rel_path != "gaza/index.html":
                errors.append(f"pages copy validation failed: {rel_path} does not contain {expect_date}")
        gaza_audio_dir = site_root / "gaza" / "audio"
        if gaza_audio_dir.exists():
            for source in gaza_audio_dir.rglob("*"):
                if not source.is_file():
                    continue
                rel_path = source.relative_to(site_root)
                target = pages_repo / rel_path
                if source.exists() and not target.exists():
                    errors.append(f"pages copy mismatch: {rel_path.as_posix()} missing from Pages repo")
                    continue
                if target.exists() and source.read_bytes() != target.read_bytes():
                    errors.append(f"pages copy mismatch: {rel_path.as_posix()} differs from source output")
    return sorted(set(errors))


def validate_gaza_public_link_consistency(
    site_root: Path,
    pages_repo: Path | None = None,
    *,
    gaza_publication_dates: tuple[str, ...] = (),
) -> list[str]:
    errors: list[str] = []
    pages_repo = _pages_repo_root_for_site_root(site_root, pages_repo)
    gaza_root = site_root / "gaza"
    surfaces = {
        "gaza/index.html": gaza_root / "index.html",
        "gaza/archive.html": gaza_root / "archive.html",
        "gaza/rss.xml": gaza_root / "rss.xml",
    }
    linked_dates_by_surface: dict[str, set[str]] = {}
    for surface, path in surfaces.items():
        text = _read_text_if_exists(path)
        linked_dates = set(GAZA_PUBLIC_HISTORY_DATE_RE.findall(text))
        linked_dates_by_surface[surface] = linked_dates
        for edition_date in sorted(linked_dates):
            if not _gaza_public_edition_is_listable(
                site_root,
                edition_date,
                pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            ):
                errors.append(
                    f"gaza public dead edition link blocked: {surface} links editions/{edition_date}/ "
                    "without a valid public edition directory"
                )
    no_update_entries = discover_gaza_no_update_entries(site_root)
    recent_no_update_dates = {entry.date for entry in no_update_entries[:GAZA_HOME_RECENT_CHECK_LIMIT]}
    for entry in no_update_entries:
        if _gaza_pages_correction_only_edition_dir(pages_repo, entry.date) is not None:
            # An authoritative, byte-matched Pages correction is a legitimate
            # zero-story edition.  It may remain represented by a historical
            # no-update marker while the public surfaces link to the correction.
            # Normal no-update records still go through the guards below.
            if _gaza_public_edition_is_listable(
                site_root,
                entry.date,
                pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            ):
                continue
        if entry.date in set(gaza_publication_dates):
            local_edition_dir = site_root / "gaza" / "editions" / entry.date
            if _gaza_public_edition_dir_is_valid(
                site_root,
                entry.date,
                local_edition_dir,
                local_edition_dir=local_edition_dir,
            ):
                continue
        if _gaza_pages_repo_has_committed_public_edition(site_root, entry.date, pages_repo):
            continue
        linked_surfaces = sorted(
            surface
            for surface, linked_dates in linked_dates_by_surface.items()
            if entry.date in linked_dates
        )
        if linked_surfaces:
            errors.append(
                f"gaza no-update date rendered as clickable edition: {entry.date}; "
                f"surfaces={', '.join(linked_surfaces)}"
            )
        index_text = _read_text_if_exists(gaza_root / "index.html")
        archive_text = _read_text_if_exists(gaza_root / "archive.html")
        missing_archive_row = entry.date not in archive_text or "No qualifying update" not in archive_text
        missing_recent_index_row = (
            entry.date in recent_no_update_dates
            and (entry.date not in index_text or "No qualifying update" not in index_text)
        )
        if missing_archive_row or missing_recent_index_row:
            errors.append(f"gaza no-update date missing rendered no-update row: {entry.date}")
    return sorted(set(errors))


def _remove_gaza_pages_no_update_for_published_edition(
    site_root: Path,
    pages_repo: Path,
    edition_date: str | None,
    *,
    dry_run: bool,
) -> list[str]:
    if not edition_date:
        return []
    local_edition_dir = site_root / "gaza" / "editions" / edition_date
    pages_edition_dir = pages_repo / "gaza" / "editions" / edition_date
    if not _gaza_public_edition_dir_is_valid(
        site_root,
        edition_date,
        local_edition_dir,
        local_edition_dir=local_edition_dir,
    ):
        return []
    if not (pages_edition_dir / "index.html").exists():
        return []
    status_path = pages_repo / "gaza" / "status" / "no-updates" / f"{edition_date}.json"
    if not status_path.exists():
        return []
    if not dry_run:
        status_path.unlink()
    return [str(status_path)]


def validate_cascadia_pages_copy_consistency(
    pages_repo: Path,
    edition_date: str,
) -> list[str]:
    failures: list[str] = []
    cascadia_root = pages_repo / "cascadia"
    edition_dir = cascadia_root / "editions" / edition_date
    map_dir = cascadia_root / "map"
    manifest_path = edition_dir / "edition_manifest.json"
    source_table_path = edition_dir / "source_table.html"
    map_source_table_path = map_dir / "source_table.html"
    map_html_path = edition_dir / "map.html"
    if not manifest_path.exists() or not source_table_path.exists() or not map_html_path.exists() or not map_source_table_path.exists():
        return failures
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ["pages copy Cascadia edition manifest is missing or invalid JSON"]
    public_story_count = int(manifest.get("public_story_count") or 0)
    source_rows = max(0, source_table_path.read_text(encoding="utf-8").count("<tr>") - 1)
    map_html_text = map_html_path.read_text(encoding="utf-8")
    m = re.search(r"Report count:\s*(\d+)", map_html_text)
    map_count = int(m.group(1)) if m else -1
    if public_story_count > 0 and public_story_count != source_rows:
        failures.append(f"pages copy count mismatch: public_story_count {public_story_count} != source_table rows {source_rows}")
    if map_count >= 0 and public_story_count != map_count:
        failures.append(f"pages copy count mismatch: public_story_count {public_story_count} != map report count {map_count}")
    if source_table_path.read_text(encoding="utf-8") != map_source_table_path.read_text(encoding="utf-8"):
        failures.append("pages copy mismatch: edition source table and map source table differ")
    forbidden = [
        "Report count: 11",
        "No reports match the current map filters",
        "Some map markers could not be displayed",
        "Open latest Cascadia map",
        "WA government",
        "ID government",
        "source_count:",
        "known_gaps:",
        "states_covered:",
    ]
    check_paths = [
        cascadia_root / "index.html",
        edition_dir / "index.html",
        source_table_path,
        map_source_table_path,
        map_html_path,
        map_dir / "index.html",
    ]
    for path in check_paths:
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8")
        for needle in forbidden:
            if needle in content:
                failures.append(f"pages copy forbidden text in {path}: {needle}")
    return sorted(set(failures))


def list_pages_public_edition_folders(pages_repo: Path, only_dispatches: tuple[str, ...] = ()) -> set[tuple[str, str]]:
    dispatches = list(ONLY_DISPATCH_CHOICES) if not only_dispatches else list(only_dispatches)
    found: set[tuple[str, str]] = set()
    for slug in dispatches:
        for edition_dir in discover_edition_dirs(pages_repo, slug):
            found.add((slug, edition_dir.name))
    return found


def maybe_commit_pages_repo(pages_repo: Path, dry_run: bool, commit: bool, pages_branch: str, lightweight_git: bool = False) -> dict[str, Any]:
    if not commit:
        return {"would_commit": False, "committed": False, "commit_sha": None, "committed_branch": None, "message": "commit flag not set"}
    if dry_run:
        return {"would_commit": True, "committed": False, "commit_sha": None, "committed_branch": None, "message": "dry run; no commit created"}

    if lightweight_git:
        _lightweight_git_set_branch(pages_repo, pages_branch)
        _lightweight_git_write_ref(pages_repo, f"refs/heads/{pages_branch}", "fake-commit")
        return {
            "would_commit": True,
            "committed": True,
            "commit_sha": "fake-commit",
            "committed_branch": pages_branch,
            "message": PUBLISH_COMMIT_MESSAGE,
        }

    add = run_git(["add", "-A"], pages_repo)
    if add.returncode != 0:
        return {"would_commit": True, "committed": False, "commit_sha": None, "committed_branch": None, "message": add.stderr.strip() or add.stdout.strip()}

    diff = run_git(["diff", "--cached", "--quiet"], pages_repo)
    if diff.returncode == 0:
        return {"would_commit": True, "committed": False, "commit_sha": None, "committed_branch": pages_branch, "message": "no changes to commit"}

    commit_result = run_git(["commit", "-m", PUBLISH_COMMIT_MESSAGE], pages_repo)
    if commit_result.returncode != 0:
        return {"would_commit": True, "committed": False, "commit_sha": None, "committed_branch": pages_branch, "message": commit_result.stderr.strip() or commit_result.stdout.strip()}

    rev = run_git(["rev-parse", "--short", "HEAD"], pages_repo)
    return {
        "would_commit": True,
        "committed": True,
        "commit_sha": rev.stdout.strip() if rev.returncode == 0 else None,
        "committed_branch": pages_branch,
        "message": PUBLISH_COMMIT_MESSAGE,
    }


def publish_pages(
    root: Path,
    pages_repo: Path,
    remote_url: str | None,
    dry_run: bool,
    commit: bool,
    no_push: bool,
    backup_root: Path = DEFAULT_BACKUP_ROOT,
    pages_branch: str = DEFAULT_PAGES_BRANCH,
    expect_date: str | None = None,
    expect_dispatches: tuple[str, ...] = (),
    only_dispatches: tuple[str, ...] = (),
    allow_listing_shrink: bool = False,
    shared_homepage_dispatch: str | None = None,
    artifact_family: str | None = None,
    visual_validation: bool = True,
) -> dict[str, Any]:
    lexical_root = Path(root)
    lexical_pages_repo = Path(pages_repo)
    _reconciliation_assert_ordinary_path(lexical_root)
    _reconciliation_assert_ordinary_path(lexical_pages_repo)
    root = lexical_root.resolve()
    pages_repo = lexical_pages_repo.resolve()
    lightweight_git = _pages_repo_is_fake_worktree(pages_repo)
    public_max_dates: dict[str, str] = {}
    dispatch_seed_dates: dict[str, str] = {}
    no_update_publish = artifact_family == "no-update"
    if artifact_family is not None and artifact_family not in PUBLISH_ARTIFACT_FAMILIES:
        return {
            "ok": False,
            "errors": [f"unsupported artifact family: {artifact_family}"],
            "warnings": [],
            "artifact_family": artifact_family,
        }
    artifact_family_errors: list[str] = []
    if no_update_publish:
        if tuple(only_dispatches) != ("gaza",):
            artifact_family_errors.append("Gaza no-update publishing requires --only-dispatch gaza")
        if expect_dispatches:
            artifact_family_errors.append("Gaza no-update publishing must not declare a normal expected edition")
        if not expect_date:
            artifact_family_errors.append("Gaza no-update publishing requires --expect-date")
    gaza_targeted = "gaza" in only_dispatches or "gaza" in expect_dispatches
    gaza_publication_dates = (
        (expect_date,)
        if expect_date and gaza_targeted and not no_update_publish
        else ()
    )
    if expect_date and gaza_targeted:
        public_max_dates["gaza"] = expect_date
        resolved_root = root.resolve()
        existing_gaza_edition = resolved_root / "output" / "dispatches" / "gaza" / "editions" / expect_date
        if existing_gaza_edition.exists():
            dispatch_seed_dates["gaza"] = expect_date
    ap_targeted = "american-pressure" in only_dispatches or "american-pressure" in expect_dispatches
    if expect_date and ap_targeted:
        public_max_dates["american-pressure"] = expect_date
        resolved_root = root.resolve()
        existing_dispatch_edition = resolved_root / "output" / "dispatches" / "american-pressure" / "editions" / expect_date
        if existing_dispatch_edition.exists():
            dispatch_seed_dates["american-pressure"] = expect_date
    # A publication scoped to another dispatch must not advance Care Line to a
    # newer intake fixture as a side effect of rebuilding the shared site. In
    # particular, the Phase 14A review set may intentionally remain
    # needs_evidence_review and must not become an unrelated publication gate.
    if "care-line" not in only_dispatches:
        existing_care_line_dates = discover_public_edition_dates(root / "output" / "site", CARE_LINE_DISPATCH_SLUG)
        if existing_care_line_dates:
            dispatch_seed_dates["care-line"] = max(existing_care_line_dates)
    removed_nested_duplicate_paths = [] if no_update_publish else remove_nested_duplicate_dispatch_paths(root / "output" / "site", dry_run)
    build = build_site(
        root,
        dry_run=dry_run,
        backup_root=backup_root,
        only_dispatches=only_dispatches,
        public_max_dates=public_max_dates,
        dispatch_seed_dates=dispatch_seed_dates,
        pages_repo=pages_repo,
        gaza_publication_dates=gaza_publication_dates,
    )
    root = root.resolve()
    site_root = root / "output" / "site"
    publish_site_root = site_root
    no_update_publish_temp: tempfile.TemporaryDirectory[str] | None = None
    if no_update_publish and pages_repo.exists():
        no_update_publish_temp = tempfile.TemporaryDirectory(prefix="bluefern-gaza-no-update-publish-")
        publish_site_root = _materialize_gaza_dry_run_validation_site(
            site_root,
            pages_repo,
            Path(no_update_publish_temp.name),
            max_public_date=public_max_dates.get("gaza"),
            gaza_publication_dates=gaza_publication_dates,
        )
    elif (
        (not dry_run)
        and pages_repo.exists()
        and gaza_publication_dates
        and ((not only_dispatches) or ("gaza" in only_dispatches))
    ):
        # A normal non-dry Gaza publish with an explicit expected date must
        # validate and copy against the same Pages-backed history candidate
        # used by dry-run. The generated source tree can legitimately omit
        # older public editions that still exist in Pages; copying it directly
        # would shrink archive/RSS history and is correctly rejected by the
        # history guard. Generic no-expect-date publishes retain the source
        # root so their existing guards can decide whether to proceed.
        no_update_publish_temp = tempfile.TemporaryDirectory(prefix="bluefern-gaza-pages-publish-")
        publish_site_root = _materialize_gaza_dry_run_validation_site(
            site_root,
            pages_repo,
            Path(no_update_publish_temp.name),
            max_public_date=public_max_dates.get("gaza"),
            gaza_publication_dates=gaza_publication_dates,
        )
    errors = list(build["errors"])
    errors.extend(artifact_family_errors)
    validation_errors, validation_warnings = validate_pages_publish(
        root,
        publish_site_root,
        pages_repo,
        require_git=not dry_run,
        expect_date=expect_date,
        expect_dispatches=expect_dispatches,
        only_dispatches=only_dispatches,
        artifact_family=artifact_family,
        gaza_publication_dates=gaza_publication_dates,
    )
    errors.extend(validation_errors)
    dispatches_to_check = () if no_update_publish else _expected_dispatches_for_date_checks(expect_date, expect_dispatches, only_dispatches)
    if not no_update_publish:
        errors.extend(
            _validate_build_public_urls_expected_date(
                build,
                expect_date,
                dispatches_to_check,
                only_dispatches,
                site_root=site_root,
            )
        )
    if no_update_publish:
        _no_update_files, no_update_errors = _gaza_no_update_publish_source_files(publish_site_root, expect_date)
        errors.extend(no_update_errors)
    warnings = list(build["warnings"])
    warnings.extend(validation_warnings)
    gaza_homepage_guard: dict[str, Any] = {
        "old_dates": [],
        "new_dates": [],
        "added_dates": [],
        "removed_dates": [],
        "recent_edition_limit": GAZA_HOME_RECENT_EDITION_LIMIT,
        "recent_edition_minimum": GAZA_HOME_RECENT_EDITION_MIN,
        "latest_expected_date": "",
        "decision": "not_checked",
        "reasons": [],
        "ok": True,
    }
    gaza_history_diagnostics: list[dict[str, Any]] = []
    gaza_surface_error_messages: list[str] = []
    gaza_scope_selected = (not only_dispatches) or ("gaza" in only_dispatches)
    if gaza_scope_selected:
        gaza_audio_root = None
        site_gaza_audio_root = site_root / "gaza" / "audio"
        pages_gaza_audio_root = pages_repo / "gaza" / "audio"
        if not site_gaza_audio_root.exists() and pages_gaza_audio_root.exists():
            gaza_audio_root = pages_repo / "gaza"
        gaza_validation_site_root = publish_site_root if (no_update_publish or not dry_run) else site_root
        dry_run_validation_temp: tempfile.TemporaryDirectory[str] | None = None
        if dry_run and not no_update_publish and pages_repo.exists():
            dry_run_validation_temp = tempfile.TemporaryDirectory(prefix="bluefern-gaza-pages-dry-run-")
            gaza_validation_site_root = _materialize_gaza_dry_run_validation_site(
                site_root,
                pages_repo,
                Path(dry_run_validation_temp.name),
                max_public_date=public_max_dates.get("gaza"),
                gaza_publication_dates=gaza_publication_dates,
            )
        gaza_homepage_guard = _gaza_homepage_recent_edition_guard(
            _read_text_if_exists(pages_repo / "gaza" / "index.html"),
            _read_text_if_exists(gaza_validation_site_root / "gaza" / "index.html"),
            discover_public_edition_dates(
                gaza_validation_site_root,
                "gaza",
                max_edition_date=public_max_dates.get("gaza"),
                pages_repo=pages_repo,
                gaza_publication_dates=gaza_publication_dates,
            ),
            allow_listing_shrink=allow_listing_shrink,
        )
        if not gaza_homepage_guard["ok"]:
            guard_reasons = "; ".join(str(item) for item in gaza_homepage_guard.get("reasons") or []) or "no specific reason recorded"
            errors.append(f"gaza homepage recent-editions guard blocked publish: {guard_reasons}")
        if no_update_publish:
            gaza_audio_root = pages_repo / "gaza"
        gaza_history_diagnostics = _gaza_public_surface_history_diagnostics(pages_repo, gaza_validation_site_root, current_audio_root=gaza_audio_root)
        if dry_run_validation_temp is not None:
            dry_run_validation_temp.cleanup()
        for report in gaza_history_diagnostics:
            if no_update_publish and str(report.get("surface") or "") not in {"gaza/archive.html", "gaza/index.html"}:
                continue
            if (report["dropped_dates"] or report["dropped_catchups"]) and not allow_listing_shrink:
                surface = str(report.get("surface") or "gaza surface")
                dropped = ", ".join(str(item) for item in report["dropped_dates"])
                dropped_catchups = ", ".join(str(item) for item in report["dropped_catchups"])
                previous_count = int(report.get("previous_count") or 0)
                current_count = int(report.get("current_count") or 0)
                gaza_surface_error_messages.append(
                    f"gaza public history shrink detected for {surface}: previous_count={previous_count}; "
                    f"current_count={current_count}; dropped_dates={dropped or 'none'}; "
                    f"dropped_catchups={dropped_catchups or 'none'}"
                )
        errors.extend(gaza_surface_error_messages)
    care_line_history_before: dict[str, set[str]] | None = None
    care_line_history_diagnostics: list[dict[str, Any]] = []
    care_line_scope_selected = CARE_LINE_DISPATCH_SLUG in only_dispatches or CARE_LINE_DISPATCH_SLUG in expect_dispatches
    if care_line_scope_selected:
        care_line_history_before = _care_line_public_surface_date_sets(pages_repo)
        care_line_history_diagnostics = _care_line_public_surface_history_diagnostics(pages_repo, site_root)
        for report in care_line_history_diagnostics:
            if report["dropped_dates"]:
                surface = str(report.get("surface") or "care-line surface")
                dropped = ", ".join(str(item) for item in report["dropped_dates"])
                errors.append(
                    f"care-line public history shrink detected for {surface}: "
                    f"previous_count={report['previous_count']}; current_count={report['current_count']}; "
                    f"dropped_dates={dropped}"
                )
            if expect_date and expect_date not in {
                *report.get("preserved_dates", []),
                *report.get("added_dates", []),
            }:
                errors.append(
                    f"expected Care Line edition missing from generated {report['surface']}: {expect_date}"
                )
    branch_result = {
        "current_branch": None,
        "target_pages_branch": pages_branch,
        "checked_out_branch": None,
        "fetch_attempted": False,
        "fetched": False,
        "created_pages_branch": False,
        "warnings": [],
        "errors": [],
    }
    if not errors and (pages_repo / ".git").exists():
        branch_result = ensure_pages_branch(pages_repo, pages_branch, dry_run=dry_run, lightweight_git=lightweight_git)
        errors.extend(branch_result["errors"])
        warnings.extend(branch_result["warnings"])
    would_copy = not errors
    copied: list[str] = []
    skipped: list[str] = []
    skip_diagnostics: list[dict[str, Any]] = []
    removed_non_publishable: list[dict[str, str]] = []
    removed_stale_artifacts: list[str] = []
    removed_gaza_no_update_markers: list[str] = []
    nested_duplicate_paths = list_nested_duplicate_dispatch_paths(pages_repo)
    commit_result = {"would_commit": bool(commit), "committed": False, "commit_sha": None, "committed_branch": None, "message": "not attempted"}
    visual_validation_result: dict[str, Any] | None = None
    preserved_pages_editions: list[dict[str, str]] = []
    pages_editions_before = list_pages_public_edition_folders(pages_repo, only_dispatches=only_dispatches)
    backfilled_build_editions = [dict(item) for item in build.get("backfilled_public_editions", [])]

    if not errors:
        if not only_dispatches or "cascadia" in only_dispatches or "food-line" in only_dispatches:
            removed_non_publishable = remove_non_publishable_pages_editions(site_root, pages_repo, dry_run=dry_run)
        if "american-pressure" in public_max_dates and (not only_dispatches or "american-pressure" in only_dispatches):
            removed_non_publishable.extend(
                remove_pages_editions_above_date(
                    pages_repo,
                    "american-pressure",
                    public_max_dates.get("american-pressure"),
                    dry_run=dry_run,
                )
            )
        if (not only_dispatches) or ("cascadia" in only_dispatches):
            removed_stale_artifacts = remove_stale_cascadia_pages_artifacts(site_root, pages_repo, dry_run=dry_run)
        shared_surface_refresh_planned = bool(shared_homepage_dispatch) or (
            not shared_homepage_dispatch and ((not only_dispatches) or ("gaza" in only_dispatches))
        )
        if no_update_publish:
            shared_surface_refresh_planned = bool(shared_homepage_dispatch)
        copied, skipped = copy_public_site_to_pages(
            publish_site_root,
            pages_repo,
            dry_run=dry_run,
            only_dispatches=only_dispatches,
            public_max_dates=public_max_dates,
            skip_diagnostics=skip_diagnostics,
            exclude_shared_release_surfaces=shared_surface_refresh_planned,
            expect_date=expect_date,
            artifact_family=artifact_family,
            gaza_publication_dates=gaza_publication_dates,
        )
        if not errors and gaza_publication_dates and ((not only_dispatches) or ("gaza" in only_dispatches)):
            removed_gaza_no_update_markers = _remove_gaza_pages_no_update_for_published_edition(
                site_root,
                pages_repo,
                expect_date,
                dry_run=dry_run,
            )
        warnings.extend(_food_line_public_edition_skip_warning(report) for report in skip_diagnostics)
        allowed_shared_surface_changes: list[str] = []
        if not errors and shared_homepage_dispatch:
            homepage_refresh = refresh_shared_release_surfaces_from_pages_inventory(
                pages_repo,
                dry_run=dry_run,
                target_dispatch=shared_homepage_dispatch,
            )
            build["shared_release_surface_refresh"] = homepage_refresh
            build["shared_homepage_refresh"] = homepage_refresh
            if not homepage_refresh["ok"]:
                errors.append(str(homepage_refresh["message"]))
            else:
                allowed_shared_surface_changes = list(homepage_refresh.get("changed_surfaces") or [])
        if not errors and not no_update_publish and not shared_homepage_dispatch and (not only_dispatches or "gaza" in only_dispatches):
            homepage_refresh = refresh_shared_release_surfaces_from_pages_inventory(
                pages_repo,
                dry_run=dry_run,
                target_dispatch="gaza",
            )
            build["shared_release_surface_refresh"] = homepage_refresh
            build["shared_homepage_refresh"] = homepage_refresh
            if not homepage_refresh["ok"]:
                errors.append(str(homepage_refresh["message"]))
            else:
                allowed_shared_surface_changes = list(homepage_refresh.get("changed_surfaces") or [])
        changed_paths_for_scope = _git_porcelain_paths(pages_repo) if not dry_run else copied
        errors.extend(
            validate_pages_repo_copy_scope(
                pages_repo,
                only_dispatches,
                changed_paths=changed_paths_for_scope,
                allowed_shared_surface_changes=allowed_shared_surface_changes,
                enforce_shared_surface_authorization=shared_surface_refresh_planned,
                artifact_family=artifact_family,
                expect_date=expect_date,
            )
        )
        if not dry_run and not no_update_publish:
            errors.extend(
                validate_pages_copy_parity(
                    root,
                    pages_repo,
                    expect_date,
                    only_dispatches=only_dispatches,
                    site_root=publish_site_root,
                )
            )
            if expect_date and ((not only_dispatches) or ("cascadia" in only_dispatches)):
                errors.extend(validate_cascadia_pages_copy_consistency(pages_repo, expect_date))
            errors.extend(
                validate_pages_repo_after_copy(
                    pages_repo,
                    publish_site_root,
                    expect_date,
                    expect_dispatches=expect_dispatches,
                    only_dispatches=only_dispatches,
                    previous_care_line_history=care_line_history_before,
                )
        )
        if not errors:
            if not dry_run and not no_update_publish:
                removed_nested_duplicate_paths = remove_nested_duplicate_dispatch_paths(pages_repo, dry_run=False)
            if commit and visual_validation and not dry_run and not no_update_publish:
                visual_validation_result = validate_public_site_visuals(
                    pages_repo,
                    screenshot_dir=root / "output" / "review" / "public-site-visuals",
                )
                if not visual_validation_result.get("ok"):
                    for issue in visual_validation_result.get("issues") or []:
                        page = issue.get("page") or "public site"
                        check = issue.get("check") or "visual_validation"
                        message = issue.get("message") or "failed"
                        errors.append(f"public site visual validation failed for {page} [{check}]: {message}")
            if not errors:
                commit_result = maybe_commit_pages_repo(
                    pages_repo,
                    dry_run=dry_run,
                    commit=commit,
                    pages_branch=pages_branch,
                    lightweight_git=lightweight_git,
                )
                if commit and not commit_result["committed"] and commit_result["message"] not in {"dry run; no commit created", "no changes to commit"}:
                    errors.append(commit_result["message"])
                pages_editions_after = list_pages_public_edition_folders(pages_repo, only_dispatches=only_dispatches)
                removed_keys = {(item.get("dispatch", ""), item.get("edition_date", "")) for item in removed_non_publishable}
                for slug, edition_date in sorted(pages_editions_before):
                    if (slug, edition_date) in removed_keys:
                        continue
                    if (slug, edition_date) in pages_editions_after:
                        preserved_pages_editions.append(
                            {
                                "dispatch": slug,
                                "edition_date": edition_date,
                                "reason": "preexisting_pages_public_edition_preserved",
                            }
                        )

    return {
        "ok": not errors,
        "source_site_path": str(site_root),
        "target_pages_repo_path": str(pages_repo),
        "remote_url": remote_url,
        "cname_value": CNAME_VALUE,
        "current_branch": branch_result["current_branch"],
        "target_pages_branch": pages_branch,
        "checked_out_branch": branch_result["checked_out_branch"],
        "committed_branch": commit_result["committed_branch"],
        "dry_run": dry_run,
        "files_that_would_be_copied": copied if dry_run else [],
        "files_copied": [] if dry_run else copied,
        "public_pages_editions_preserved": preserved_pages_editions,
        "public_editions_backfilled": backfilled_build_editions,
        "gaza_editions_discovered": build.get("gaza_editions_discovered", []),
        "gaza_archive_entries_written": build.get("gaza_archive_entries_written", []),
        "gaza_editions_skipped": build.get("gaza_editions_skipped", []),
        "public_pages_editions_removed": [] if dry_run else removed_non_publishable,
        "public_pages_editions_that_would_be_removed": removed_non_publishable if dry_run else [],
        "non_publishable_pages_editions_removed": [] if dry_run else [item["path"] for item in removed_non_publishable],
        "non_publishable_pages_editions_that_would_be_removed": [item["path"] for item in removed_non_publishable] if dry_run else [],
        "stale_pages_artifacts_removed": [] if dry_run else removed_stale_artifacts,
        "stale_pages_artifacts_that_would_be_removed": removed_stale_artifacts if dry_run else [],
        "gaza_no_update_markers_removed": [] if dry_run else removed_gaza_no_update_markers,
        "gaza_no_update_markers_that_would_be_removed": removed_gaza_no_update_markers if dry_run else [],
        "nested_duplicate_dispatch_paths_removed": [] if dry_run else removed_nested_duplicate_paths,
        "nested_duplicate_dispatch_paths_that_would_be_removed": nested_duplicate_paths if dry_run else [],
        "files_that_would_be_skipped": skipped,
        "food_line_public_edition_skip_diagnostics": skip_diagnostics,
        "would_copy": would_copy,
        "copied": bool(copied) and not dry_run,
        "would_commit": bool(commit),
        "committed": commit_result["committed"],
        "commit_sha": commit_result["commit_sha"],
        "local_pages_copy_ok": bool(copied) and not errors,
        "pages_commit_ok": commit_result["committed"],
        "message": commit_result["message"],
        "would_push": False,
        "pushed": False,
        "no_push": no_push,
        "manual_push_command": manual_push_command(pages_repo, pages_branch),
        "expect_date": expect_date,
        "expect_dispatches": list(expect_dispatches),
        "only_dispatches": list(only_dispatches),
        "artifact_family": artifact_family,
        "paid_detail_excluded_from_public": not public_site_contains_detail_artifacts(site_root)
        and not public_site_contains_blocked_public_text(site_root),
        "warnings": warnings,
        "errors": errors,
        "build": build,
        "gaza_public_surface_history": gaza_history_diagnostics,
        "gaza_homepage_recent_edition_guard": gaza_homepage_guard,
        "care_line_public_surface_history": care_line_history_diagnostics,
        "public_site_visual_validation": visual_validation_result,
    }


def normalize_expect_dispatches(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if not values:
        return ()
    if "all" in values:
        if len(values) > 1:
            raise ValueError("--expect-dispatch all cannot be combined with another --expect-dispatch value")
        return ALL_EXPECT_DISPATCHES
    return tuple(values)


def normalize_only_dispatches(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if not values:
        return ()
    normalized: list[str] = []
    for raw in values:
        for token in str(raw).split(","):
            value = token.strip().lower()
            if not value:
                continue
            if value not in ONLY_DISPATCH_CHOICES:
                raise ValueError(f"--only-dispatch must be one of: {', '.join(ONLY_DISPATCH_CHOICES)}")
            if value not in normalized:
                normalized.append(value)
    return tuple(normalized)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Dispatches From The Blue Fern Co. static site.")
    parser.add_argument("--dry-run", action="store_true", help="Report planned writes without touching output files.")
    parser.add_argument("--backup-root", default=str(DEFAULT_BACKUP_ROOT), help="Outside-repo backup root.")
    parser.add_argument("--pages-repo", help="Local GitHub Pages repo root to receive output/site files.")
    parser.add_argument("--remote-url", help="Expected GitHub remote URL for reporting.")
    parser.add_argument("--pages-branch", default=DEFAULT_PAGES_BRANCH, help="Git branch GitHub Pages deploys from.")
    parser.add_argument("--expect-date", help="Optional YYYY-MM-DD date expected in generated public archives/editions.")
    parser.add_argument(
        "--expect-dispatch",
        action="append",
        choices=EXPECT_DISPATCH_CHOICES,
        default=[],
        help="Dispatch whose --expect-date edition must be present: gaza, cascadia, or all. Repeat for multiple dispatches. If omitted with --expect-date, legacy full-site checks are used.",
    )
    parser.add_argument(
        "--only-dispatch",
        action="append",
        default=[],
        help="Build/copy only selected dispatches (repeat or comma-separate): gaza, cascadia, american-pressure, food-line.",
    )
    parser.add_argument("--commit", action="store_true", help="Commit copied Pages repo changes locally.")
    parser.add_argument("--no-push", action="store_true", help="Explicitly skip push. Push is always skipped by this publisher.")
    parser.add_argument(
        "--allow-listing-shrink",
        action="store_true",
        help="Allow Gaza public history surfaces to lose dates when intentionally pruning historical public listings.",
    )
    parser.add_argument(
        "--shared-homepage-dispatch",
        choices=ONLY_DISPATCH_CHOICES,
        help="Refresh the shared root homepage from the Pages inventory for this explicit dispatch.",
    )
    parser.add_argument(
        "--artifact-family",
        choices=PUBLISH_ARTIFACT_FAMILIES,
        help="Publish a bounded artifact family instead of the dispatch's full public surface.",
    )
    args = parser.parse_args(argv)
    try:
        expect_dispatches = normalize_expect_dispatches(tuple(args.expect_dispatch))
        only_dispatches = normalize_only_dispatches(tuple(args.only_dispatch))
    except ValueError as exc:
        parser.error(str(exc))
    if args.pages_repo:
        result = publish_pages(
            Path.cwd(),
            Path(args.pages_repo),
            args.remote_url,
            dry_run=args.dry_run,
            commit=args.commit,
            no_push=args.no_push,
            allow_listing_shrink=args.allow_listing_shrink,
            shared_homepage_dispatch=args.shared_homepage_dispatch,
            backup_root=Path(args.backup_root),
            pages_branch=args.pages_branch,
            expect_date=args.expect_date,
            expect_dispatches=expect_dispatches,
            only_dispatches=only_dispatches,
            artifact_family=args.artifact_family,
        )
    else:
        if args.artifact_family:
            parser.error("--artifact-family requires --pages-repo")
        public_max_dates: dict[str, str] = {}
        dispatch_seed_dates: dict[str, str] = {}
        gaza_targeted = "gaza" in only_dispatches or "gaza" in expect_dispatches
        if args.expect_date and gaza_targeted:
            public_max_dates["gaza"] = args.expect_date
            resolved_root = Path.cwd().resolve()
            existing_gaza_edition = resolved_root / "output" / "dispatches" / "gaza" / "editions" / args.expect_date
            if existing_gaza_edition.exists():
                dispatch_seed_dates["gaza"] = args.expect_date
        ap_targeted = "american-pressure" in only_dispatches or "american-pressure" in expect_dispatches
        if args.expect_date and ap_targeted:
            public_max_dates["american-pressure"] = args.expect_date
            resolved_root = Path.cwd().resolve()
            existing_dispatch_edition = resolved_root / "output" / "dispatches" / "american-pressure" / "editions" / args.expect_date
            if existing_dispatch_edition.exists():
                dispatch_seed_dates["american-pressure"] = args.expect_date
        result = build_site(
            Path.cwd(),
            dry_run=args.dry_run,
            backup_root=Path(args.backup_root),
            only_dispatches=only_dispatches,
            public_max_dates=public_max_dates,
            dispatch_seed_dates=dispatch_seed_dates,
        )
        result_errors = list(result.get("errors", []))
        if args.expect_date:
            dispatches_to_check = _expected_dispatches_for_date_checks(args.expect_date, expect_dispatches, only_dispatches)
            site_root = Path.cwd().resolve() / "output" / "site"
            result_errors.extend(
                _validate_build_public_urls_expected_date(
                    result,
                    args.expect_date,
                    dispatches_to_check,
                    only_dispatches,
                    site_root=site_root,
                )
            )
            for dispatch_slug in dispatches_to_check:
                edition_index = site_root / dispatch_slug / "editions" / args.expect_date / "index.html"
                if not edition_index.exists():
                    result_errors.append(f"expected {dispatch_slug} edition missing from output/site: {args.expect_date}")
        if result_errors:
            result["errors"] = result_errors
            result["ok"] = False
        result_warnings = list(result.get("warnings", []))
        result_warnings.append("No --pages-repo provided: wrote only to output/site and did not modify a Pages repo.")
        result["warnings"] = result_warnings
        result["pages_repo_modified"] = False
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
