import json
import shutil
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import bluefern_dispatches.generator as generator
from fixture_lifecycle import mark_fixture_setup_complete, register_fixture_root
from scripts.test_storage_admission import (
    estimate_tree_bytes,
    require_copy_capacity,
    require_test_root_capacity,
)

from bluefern_dispatches.generator import (
    BASE_URL,
    CASCADIA_LOGO_ASSET,
    CASCADIA_PUBLIC_DESCRIPTION,
    CNAME_VALUE,
    DEFAULT_BACKUP_ROOT,
    DispatchConfig,
    FAVICON_ASSETS,
    ROOT_DESCRIPTION,
    ROOT_MASTHEAD_ASSET,
    SourceRecord,
    StoryRecord,
    build_site,
    ensure_public_detail_separation,
    publish_pages,
    normalize_expect_dispatches,
    normalize_only_dispatches,
    public_edition_subtitle,
    validate_pages_repo_copy_scope,
    validate_pages_publish,
    validate_pages_repo_after_copy,
    validate_traceability,
)


def add_cascadia_dispatch_edition(work: Path, edition_date: str) -> None:
    end = date.fromisoformat(edition_date)
    start = end - timedelta(days=6)
    coverage_label = f"{start.strftime('%b')} {start.day}–{end.strftime('%b')} {end.day}, {end.year}"
    edition = work / "output" / "dispatches" / "cascadia" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text(
        f'''<!doctype html>
<html>
<head>
  <link rel="stylesheet" href="../../assets/site.css">
</head>
<body>
  <nav><a href="/">Dispatches Home</a><a href="/cascadia/">The Cascadia Briefing</a></nav>
  <main class="briefing"><a href="{BASE_URL}/cascadia/editions/{edition_date}/">The Cascadia Briefing</a><img src="../../assets/{CASCADIA_LOGO_ASSET}"></main>
</body>
</html>''',
        encoding="utf-8",
    )
    (edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "cascadia",
                "edition_date": edition_date,
                "briefing_type": "weekly",
                "cadence": "weekly",
                "edition_type": "weekly",
                "coverage_start": start.isoformat(),
                "coverage_end": edition_date,
                "coverage_label": coverage_label,
                "public_coverage_label": coverage_label,
                "public_coverage_range": {
                    "coverage_start": start.isoformat(),
                    "coverage_end": edition_date,
                },
                "week_label": f"{end.isocalendar().year}-W{end.isocalendar().week:02d}",
                "source_count": 1,
                "story_count": 1,
                "source_manifest_path": str(edition / "sources_manifest.json"),
                "curation_manifest_path": str(edition / "curation_manifest.json"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_id": "src-001", "title": "Source", "url": "https://example.com/source"}]),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "story-001", "source_ids": ["src-001"]}]),
        encoding="utf-8",
    )


def registered_site_work_root(request, tmp_path_factory, prefix: str = "dispatches-site") -> Path:
    repo = Path(__file__).parent.parent
    work = tmp_path_factory.mktemp(prefix)
    register_fixture_root(request, work)
    require_copy_capacity(work, repo / "assets")
    copy_repo_assets(repo, work)
    require_test_root_capacity(work, projected_bytes=16384)
    mark_fixture_setup_complete(request, work)
    return work


def copy_repo_assets(repo: Path, work: Path) -> None:
    assets_root = repo / "assets"
    require_copy_capacity(work.parent, assets_root)
    work_assets = work / "assets"
    work_assets.mkdir(parents=True, exist_ok=True)
    for asset in assets_root.iterdir():
        if asset.is_file():
            (work_assets / asset.name).write_bytes(asset.read_bytes())


def copy_care_line_data(repo: Path, work: Path) -> None:
    source_root = repo / "data" / "dispatches" / "care-line"
    require_copy_capacity(work, source_root)
    target_root = work / "data" / "dispatches" / "care-line"
    shutil.copytree(source_root, target_root)


def copy_tree_if_exists(src: Path, dst: Path) -> None:
    if src.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True)


def write_care_line_approved_release_fixture(work: Path, edition_date: str) -> None:
    review_root = work / "data" / "dispatches" / "care-line" / "review"
    sources_root = work / "data" / "dispatches" / "care-line" / "sources" / edition_date
    sources_root.mkdir(parents=True, exist_ok=True)
    (sources_root / "manual_sources.json").write_text("[]", encoding="utf-8")
    approved_id = "care-line-candidate-20260809-test"
    proposal = {
        "schema_version": "bluefern.care_line.proposed_edition.v1",
        "edition_date": edition_date,
        "headline": "Food assistance demand rises across Central New York as SNAP changes loom",
        "approved_signal_ids": [approved_id],
        "source_adequacy_status": "LIMITED_SOURCE_UPDATE",
        "source_adequacy_label": "Limited-source update",
        "edition_summary": "A food bank serving Central New York reports continued growth in food-assistance demand and is preparing for additional pressure as SNAP changes approach.",
    }
    review_snapshot = {
        "schema_version": "bluefern.care_line.review_snapshot.v2",
        "edition_date": edition_date,
        "reviewed_at": f"{edition_date}T00:00:00Z",
        "review_payload": {
            "items": [
                {
                    "candidate_id": approved_id,
                    "source_name": "AOL.com",
                    "source_title": "Food assistance need grows across Central New York as SNAP changes loom",
                    "source_url": "https://www.localsyr.com/news/local-news/food-assistance-need-grows-across-central-new-york-as-snap-changes-loom",
                    "source_date": edition_date,
                    "approved_geography": "Central New York",
                    "approved_public_claim": "A food bank serving Central New York reports continued growth in food-assistance demand and is preparing for additional pressure as SNAP changes approach.",
                    "bounded_public_summary": "A food bank serving Central New York reports continued growth in food-assistance demand and is preparing for additional pressure as SNAP changes approach.",
                    "approved_service_line": "food_assistance",
                    "approved_event_type": "service_pressure",
                    "approved_access_consequence": "increased demand",
                    "evidence_level": "article_excerpt",
                    "exact_supporting_passage": "Food assistance demand is rising across Central New York, and the Food Bank of Central New York is preparing for additional pressure as SNAP changes loom.",
                    "notes": "Test fixture for care-line scoped publish regression.",
                }
            ]
        },
    }
    (review_root / "proposed-editions").mkdir(parents=True, exist_ok=True)
    (review_root / "signal-reviews").mkdir(parents=True, exist_ok=True)
    (review_root / "proposed-editions" / f"{edition_date}.json").write_text(json.dumps(proposal, indent=2), encoding="utf-8")
    (review_root / "signal-reviews" / f"{edition_date}.json").write_text(json.dumps(review_snapshot, indent=2), encoding="utf-8")


@pytest.fixture(scope="session")
def built_site_template(request, tmp_path_factory):
    import os
    from fixture_lifecycle import mark_fixture_setup_complete, register_fixture_root

    repo = Path(__file__).parent.parent
    test_root = tmp_path_factory.mktemp("dispatches-site-template")
    register_fixture_root(request, test_root, group="built-site-template")
    work = test_root / "repo"
    copy_repo_assets(repo, work)
    copy_care_line_data(repo, work)
    backup_root = test_root / "dispatches-bluefern-backups"
    previous_seed = os.environ.get("BLUEFERN_SEED_EDITION_DATE")
    os.environ["BLUEFERN_SEED_EDITION_DATE"] = "2026-05-03"
    try:
        add_cascadia_dispatch_edition(work, "2026-05-03")
        result = build_site(
            work,
            dry_run=False,
            backup_root=backup_root,
            dispatch_seed_dates={"care-line": "2026-05-23"},
        )
        mark_fixture_setup_complete(request, test_root)
        yield work, backup_root, result
    finally:
        if previous_seed is None:
            os.environ.pop("BLUEFERN_SEED_EDITION_DATE", None)
        else:
            os.environ["BLUEFERN_SEED_EDITION_DATE"] = previous_seed


@pytest.fixture()
def built_site(request, tmp_path_factory, built_site_template):
    from fixture_lifecycle import mark_fixture_setup_complete, register_fixture_root

    template_work, template_backup_root, result = built_site_template
    test_root = tmp_path_factory.mktemp("dispatches-site-copy")
    register_fixture_root(request, test_root, parent_group="built-site-template")
    work = test_root / "repo"
    backup_root = test_root / "dispatches-bluefern-backups"
    # Admit both full copies before either copy begins; retain one reserve
    # after their combined projected size, even when the source trees are on
    # another volume.
    require_copy_capacity(test_root, template_work)
    require_copy_capacity(test_root, template_backup_root)
    combined_projected_bytes = estimate_tree_bytes(template_work) + estimate_tree_bytes(template_backup_root)
    require_test_root_capacity(test_root, projected_bytes=combined_projected_bytes)
    shutil.copytree(template_work, work)
    shutil.copytree(template_backup_root, backup_root)
    mark_fixture_setup_complete(request, test_root)
    return work, backup_root, result


def read(path):
    return path.read_text(encoding="utf-8")


def test_source_css_preserves_dispatches_homepage_card_styles():
    css_text = read(Path(__file__).resolve().parents[1] / "assets" / "site.css")

    assert ".edition-card" in css_text
    assert ".dispatch-card--featured" in css_text
    assert ".active-grid" in css_text
    assert ".topic-badge--food-line" in css_text


def assert_favicon_links(html):
    expected = [
        '<link rel="icon" href="/assets/favicon.ico" sizes="any">',
        '<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32x32.png">',
        '<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16x16.png">',
        '<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">',
    ]
    for tag in expected:
        assert tag in html
    assert "href=\"assets/favicon" not in html
    assert "href=\"../../assets/favicon" not in html


def test_landing_page_links_and_blue_fern_scheme(built_site):
    work, _, result = built_site
    index = work / "output" / "site" / "index.html"
    css = work / "output" / "site" / "assets" / "site.css"

    assert result["ok"] is True
    assert index.exists()
    html = read(index)
    nav = html.split("<nav>", 1)[1].split("</nav>", 1)[0]
    assert nav == (
        '<a href="/gaza/">Gaza</a>'
        '<a href="/american-pressure/">American Pressure</a>'
        '<a href="/food-line/">Food Line Dispatch</a>'
    )
    assert 'href="/gaza/"' in nav
    assert 'href="/american-pressure/"' in nav
    assert 'href="/food-line/"' in nav
    assert 'href="/cascadia/"' not in nav
    assert 'href="/care-line/"' not in nav
    assert html.count('class="dispatch-card"') == 3
    assert 'href="/american-pressure/"' in html
    assert "Dispatches From Gaza" in html
    assert "The American Pressure Dispatch" in html
    assert "Food Line Dispatch" in html
    card_grid = html.split('<ul class="dispatch-grid">', 1)[1].split("</ul>", 1)[0]
    assert "The Care Line Dispatch" not in card_grid
    assert "The Cascadia Briefing" not in card_grid
    assert "Daily source-backed food insecurity pressure signals across the United States" in html
    assert '<img class="dispatch-card-logo" src="/food-line/assets/food-line-logo.png"' not in html
    assert 'class="dispatch-card-watermark"' in html
    assert 'class="dispatch-card-content"' in html
    assert '--dispatch-card-watermark: url(\'/food-line/assets/food-line-logo.png\')' in html
    assert '--dispatch-card-watermark: url(\'/gaza/assets/gaza-logo.png\')' in html
    assert 'href="/cascadia/detention-watch/"' not in html
    assert "Related: Cascadia Detention Watch" not in html
    assert "Immigration detention monitoring for WA, OR, and ID." not in html
    assert "dispatch-card-links" not in html
    assert "Cascadia Systems Dispatch" not in html
    css_text = read(css)
    assert "--bf-dark-blue: #1E3F4F" in css_text
    assert "--bf-background-cream: #EFE7DA" in css_text
    assert "--bf-accent-blue-grey: #4E6B79" in css_text
    assert "--blue-fern: var(--bf-accent-blue-grey)" in css_text
    assert "opacity: 0.045;" in css_text
    assert "pointer-events: none;" in css_text
    assert "position: absolute;" in css_text
    assert "z-index: 0;" in css_text
    assert "z-index: 1;" in css_text
    assert "background-position: center" in css_text
    assert "background-size: min(76%, 19rem) auto" in css_text
    assert ".edition-card" in css_text
    assert ".dispatch-card--featured" in css_text
    assert ".active-grid" in css_text
    assert ".topic-badge--food-line" in css_text
    assert f'src="assets/{ROOT_MASTHEAD_ASSET}"' in html
    assert ROOT_DESCRIPTION in html
    assert "<h1>Dispatches From The Blue Fern Co.</h1>" not in html
    root_hero = html.split('<section class="hero root-hero">', 1)[1].split("</section>", 1)[0]
    assert '<img class="publisher-mark" src="assets/bluefern.png"' not in root_hero


def test_favicon_assets_are_copied_and_linked_from_public_html(built_site):
    work, _, _ = built_site
    site = work / "output" / "site"

    for asset in FAVICON_ASSETS:
        assert (work / "assets" / asset).exists()
        assert (site / "assets" / asset).read_bytes() == (work / "assets" / asset).read_bytes()

    pages = [
        site / "index.html",
        site / "gaza" / "index.html",
        site / "gaza" / "archive.html",
        site / "gaza" / "editions" / "2026-05-03" / "index.html",
        site / "cascadia" / "index.html",
        site / "cascadia" / "archive.html",
        site / "cascadia" / "editions" / "2026-05-03" / "index.html",
        site / "care-line" / "index.html",
        site / "care-line" / "archive.html",
        site / "care-line" / "editions" / "2026-05-23" / "index.html",
        site / "care-line" / "editions" / "2026-05-23" / "source_table.html",
        site / "care-line" / "editions" / "2026-05-23" / "claim_ledger.html",
    ]
    for page in pages:
        assert_favicon_links(read(page))


def test_build_adds_favicons_to_existing_public_edition_html(monkeypatch, request, tmp_path_factory):
    work = registered_site_work_root(request, tmp_path_factory, "dispatches-favicon")
    old_edition = work / "output" / "site" / "cascadia" / "editions" / "2026-04-26"
    old_edition.mkdir(parents=True)
    (old_edition / "index.html").write_text(
        '<!doctype html>\n<html><head>\n  <link rel="stylesheet" href="../../assets/site.css">\n</head><body>Old weekly page</body></html>\n',
        encoding="utf-8",
    )
    (old_edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "cascadia",
                "edition_date": "2026-04-26",
                "briefing_type": "weekly",
                "coverage_start": "2026-04-20",
                "coverage_end": "2026-04-26",
                "coverage_label": "Apr 20-26, 2026",
                "week_label": "2026-W17",
                "public_story_count": 1,
                "source_count": 1,
                "story_count": 1,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (old_edition / "sources_manifest.json").write_text(
        json.dumps(
            [
                {
                    "source_record_id": "old-src-1",
                    "url": "https://example.com/source",
                    "title": "Source-backed report",
                }
            ],
            indent=2,
        ),
        encoding="utf-8",
    )
    (old_edition / "curation_manifest.json").write_text(
        json.dumps(
            [
                {
                    "story_id": "old-story-1",
                    "title": "Old weekly page",
                    "included_in_public_summary": True,
                    "source_urls": ["https://example.com/source"],
                }
            ],
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("BLUEFERN_SEED_EDITION_DATE", "2026-05-03")

    result = build_site(work, dry_run=False, backup_root=work / "backup")

    assert result["ok"] is True
    assert_favicon_links(read(old_edition / "index.html"))


def test_landing_page_uses_scalable_card_grid_and_copies_masthead(built_site):
    work, _, _ = built_site
    index = read(work / "output" / "site" / "index.html")
    css_path = work / "output" / "site" / "assets" / "site.css"

    assert '<ul class="dispatch-grid">' in index
    assert 'class="dispatch-card"' in index
    assert 'class="dispatch-card-logo"' not in index
    css_text = read(css_path)
    assert 'class="dispatch-card-watermark"' in index
    assert 'class="dispatch-card-content"' in index
    assert 'grid-template-columns: repeat(2, minmax(0, 1fr));' in css_text
    assert '@media (max-width: 800px)' in css_text
    assert 'grid-template-columns: 1fr;' in css_text
    assert (work / "output" / "site" / "assets" / ROOT_MASTHEAD_ASSET).exists()
    assert (work / "output" / "site" / "food-line" / "assets" / "food-line-logo.png").exists()


def test_homepage_lists_public_dispatch_cards(built_site):
    work, _, _ = built_site
    index = read(work / "output" / "site" / "index.html")
    nav = index.split("<nav>", 1)[1].split("</nav>", 1)[0]
    card_grid = index.split('<ul class="dispatch-grid">', 1)[1].split("</ul>", 1)[0]
    cards = re.findall(r'<li class="dispatch-card".*?<a href="([^"]+)">.*?<strong>([^<]+)</strong>', card_grid, re.DOTALL)

    assert nav.count("<a ") == 3
    assert 'href="/gaza/">Gaza</a>' in nav
    assert 'href="/american-pressure/">American Pressure</a>' in nav
    assert 'href="/food-line/">Food Line Dispatch</a>' in nav
    assert 'href="/care-line/"' not in nav
    assert 'href="/cascadia/"' not in nav
    assert cards == [
        ("/gaza/", "Dispatches From Gaza"),
        ("/american-pressure/", "The American Pressure Dispatch"),
        ("/food-line/", "Food Line Dispatch"),
    ]
    assert 'href="/care-line/"' not in card_grid
    assert 'href="/cascadia/"' not in card_grid


def test_gaza_content_and_requested_logo_placement(built_site):
    work, _, _ = built_site
    gaza_index = read(work / "output" / "site" / "gaza" / "index.html")
    gaza_edition = read(work / "output" / "site" / "gaza" / "editions" / "2026-05-03" / "index.html")

    assert 'src="assets/gaza-logo.png"' in gaza_index
    assert 'src="/assets/bluefern.png"' in gaza_index
    assert 'href="https://thebluefernco.com/"' in gaza_index
    assert "How Israel Is Using the Same Tactics in Lebanon That It Did in Gaza" in gaza_edition
    assert 'src="../../assets/gaza-logo.png"' in gaza_edition
    assert 'src="/assets/bluefern.png"' in gaza_edition


def test_dispatch_pages_link_back_to_dispatches_home(built_site):
    work, _, _ = built_site
    site = work / "output" / "site"
    pages = [
        site / "gaza" / "index.html",
        site / "gaza" / "archive.html",
        site / "gaza" / "editions" / "2026-05-03" / "index.html",
        site / "cascadia" / "index.html",
        site / "cascadia" / "archive.html",
        site / "cascadia" / "editions" / "2026-05-03" / "index.html",
        site / "care-line" / "index.html",
        site / "care-line" / "archive.html",
        site / "care-line" / "editions" / "2026-05-23" / "index.html",
    ]

    for page in pages:
        html = read(page)
        assert 'href="/">Dispatches Home</a>' in html

    gaza_edition = read(site / "gaza" / "editions" / "2026-05-03" / "index.html")
    cascadia_edition = read(site / "cascadia" / "editions" / "2026-05-03" / "index.html")
    care_line_edition = read(site / "care-line" / "editions" / "2026-05-23" / "index.html")
    assert 'href="/gaza/">Dispatches From Gaza</a>' in gaza_edition
    assert 'href="/cascadia/">The Cascadia Briefing</a>' in cascadia_edition
    assert 'href="/care-line/">The Care Line Dispatch</a>' in care_line_edition


def test_cascadia_page_and_dated_edition_url(built_site):
    work, _, _ = built_site
    cascadia_index = read(work / "output" / "site" / "cascadia" / "index.html")
    cascadia_edition = work / "output" / "site" / "cascadia" / "editions" / "2026-05-03" / "index.html"

    assert "The Cascadia Briefing" in cascadia_index
    assert CASCADIA_PUBLIC_DESCRIPTION in cascadia_index
    assert "Signal Pack" in cascadia_index
    assert "Most recent archived briefing" in cascadia_index
    assert "Pressure Map" in cascadia_index
    assert "Detention Watch" in cascadia_index
    assert "Recent Editions" in cascadia_index
    assert "Historical Cascadia archive" in cascadia_index
    assert "Cascadia is currently inactive" in cascadia_index
    assert "no scheduled new briefings are currently being produced" in cascadia_index
    assert "A weekly source-backed systems briefing for Washington, Oregon, and Idaho." not in cascadia_index
    assert "Open latest Cascadia pressure map" in cascadia_index
    assert "Latest Detention Watch" not in cascadia_index
    assert 1 <= cascadia_index.count('href="/cascadia/detention-watch/"') <= 2
    assert 'href="/cascadia/detention-watch/"' in cascadia_index
    assert "Open Detention Watch" in cascadia_index
    assert "Read briefing" in cascadia_index
    map_path = work / "output" / "site" / "cascadia" / "editions" / "2026-05-03" / "map.html"
    if map_path.exists():
        assert "View map" in cascadia_index
    assert 'href="/cascadia/"' not in cascadia_index
    assert f"assets/{CASCADIA_LOGO_ASSET}" in cascadia_index
    assert cascadia_edition.exists()
    assert f"{BASE_URL}/cascadia/editions/2026-05-03/" in read(cascadia_edition)
    assert "class=\"briefing\"" in read(cascadia_edition)


def test_detention_watch_links_have_no_malformed_paths(built_site):
    work, _, _ = built_site
    root_index = read(work / "output" / "site" / "index.html")
    cascadia_index = read(work / "output" / "site" / "cascadia" / "index.html")
    assert root_index.count('href="/cascadia/detention-watch/"') <= 1
    for html in (root_index, cascadia_index):
        assert "//cascadia/detention-watch" not in html
        assert "/cascadia/cascadia/detention-watch" not in html


def test_build_does_not_publish_synthetic_current_cascadia_edition(monkeypatch, request, tmp_path_factory):
    work = registered_site_work_root(request, tmp_path_factory, "dispatches-synthetic")
    stale_daily = work / "output" / "site" / "cascadia" / "editions" / "2026-05-04"
    stale_daily.mkdir(parents=True)
    (stale_daily / "index.html").write_text("<html>daily</html>", encoding="utf-8")
    (stale_daily / "edition_manifest.json").write_text(
        json.dumps({"dispatch_slug": "cascadia", "edition_date": "2026-05-04", "briefing_type": "daily"}),
        encoding="utf-8",
    )
    add_cascadia_site_edition(work / "output" / "site", "2026-05-03")
    add_cascadia_dispatch_edition(work, "2026-05-03")
    monkeypatch.setenv("BLUEFERN_SEED_EDITION_DATE", "2026-05-12")

    result = build_site(work, dry_run=False, backup_root=work / "backup")

    assert result["ok"] is True
    assert not (work / "output" / "site" / "cascadia" / "editions" / "2026-05-11").exists()
    assert not stale_daily.exists()
    index = read(work / "output" / "site" / "cascadia" / "index.html")
    assert 'href="editions/2026-05-03/"' in index
    assert "2026-05-11" not in index


def test_zero_story_cascadia_subtitle_reflects_review_threshold(built_site):
    work, _, _ = built_site
    site_root = work / "output" / "site"
    dispatch = DispatchConfig("cascadia", "The Cascadia Briefing", "2026-05-10", "Weekly", CASCADIA_LOGO_ASSET, [], [])
    add_cascadia_site_edition(site_root, "2026-05-10")
    manifest_path = site_root / "cascadia" / "editions" / "2026-05-10" / "edition_manifest.json"
    manifest = json.loads(read(manifest_path))
    manifest["public_story_count"] = 0
    manifest["public_archive_subtitle"] = "0 stories | No qualifying public signals identified"
    manifest["minimum_review_threshold_met"] = False
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert public_edition_subtitle(site_root, dispatch, "2026-05-10") == "Reviewed week | No qualifying source-backed regional signals surfaced"

    manifest["minimum_review_threshold_met"] = True
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert public_edition_subtitle(site_root, dispatch, "2026-05-10") == "Reviewed week | No qualifying source-backed regional signals identified"


def test_cascadia_logo_asset_is_copied_to_public_locations(built_site):
    work, _, _ = built_site
    source_logo = work / "assets" / CASCADIA_LOGO_ASSET
    global_logo = work / "output" / "site" / "assets" / CASCADIA_LOGO_ASSET
    cascadia_logo = work / "output" / "site" / "cascadia" / "assets" / CASCADIA_LOGO_ASSET
    cascadia_index = read(work / "output" / "site" / "cascadia" / "index.html")
    cascadia_archive = read(work / "output" / "site" / "cascadia" / "archive.html")
    cascadia_edition = read(work / "output" / "site" / "cascadia" / "editions" / "2026-05-03" / "index.html")

    assert global_logo.read_bytes() == source_logo.read_bytes()
    assert cascadia_logo.read_bytes() == source_logo.read_bytes()
    assert f'src="assets/{CASCADIA_LOGO_ASSET}"' in cascadia_index
    assert f'src="assets/{CASCADIA_LOGO_ASSET}"' in cascadia_archive
    assert f'src="../../assets/{CASCADIA_LOGO_ASSET}"' in cascadia_edition


def test_public_cascadia_pages_use_current_public_name(built_site):
    work, _, _ = built_site
    cascadia_pages = [
        work / "output" / "site" / "cascadia" / "index.html",
        work / "output" / "site" / "cascadia" / "archive.html",
        work / "output" / "site" / "cascadia" / "editions" / "2026-05-03" / "index.html",
        work / "output" / "site" / "cascadia" / "rss.xml",
    ]

    for page in cascadia_pages:
        html = read(page)
        assert "The Cascadia Briefing" in html
        assert "Cascadia Systems Dispatch" not in html


def test_american_pressure_index_links_to_map_only(built_site):
    work, _, _ = built_site
    ap_index = read(work / "output" / "site" / "american-pressure" / "index.html")
    assert 'href="map/"' in ap_index
    assert 'href="dashboard/"' not in ap_index
    assert "What American Pressure Tracks" in ap_index
    assert "What it tracks:" in ap_index
    assert "What it does not claim:" in ap_index
    assert "How to read it:" in ap_index


def test_manifests_and_source_traceability(built_site):
    work, _, _ = built_site
    edition_dir = work / "output" / "site" / "cascadia" / "editions" / "2026-05-03"
    edition_manifest = json.loads(read(edition_dir / "edition_manifest.json"))
    sources_manifest = json.loads(read(edition_dir / "sources_manifest.json"))
    curation_manifest = json.loads(read(edition_dir / "curation_manifest.json"))

    assert edition_manifest["dispatch_slug"] == "cascadia"
    assert edition_manifest["source_count"] >= 1
    assert edition_manifest["story_count"] >= 1
    assert edition_manifest["source_manifest_path"].endswith("sources_manifest.json")
    assert sources_manifest[0]["source_id"]
    assert curation_manifest[0]["source_ids"]


def test_public_stories_require_sources_unless_editorial():
    dispatch = DispatchConfig(
        slug="test",
        name="Test Dispatch",
        edition_date="2026-05-03",
        tagline="Test",
        logo="logo.png",
        sources=[],
        stories=[
            StoryRecord(
                story_id="story-001",
                title="Unsupported claim",
                summary="A factual public story with no sources.",
                category="public-safety",
                score=10,
                scoring_reasons=[],
                included_in_public_summary=True,
                included_in_detail_dataset=False,
                source_ids=[],
            )
        ],
    )
    assert validate_traceability([dispatch])


def test_editorial_admin_copy_may_render_with_explicit_marker():
    dispatch = DispatchConfig(
        slug="test",
        name="Test Dispatch",
        edition_date="2026-05-03",
        tagline="Test",
        logo="logo.png",
        sources=[],
        stories=[
            StoryRecord(
                story_id="story-001",
                title="Administrative copy",
                summary="This page is being prepared.",
                category="editorial-admin",
                score=0,
                scoring_reasons=[],
                included_in_public_summary=True,
                included_in_detail_dataset=False,
                source_ids=[],
                editorial_admin_copy=True,
            )
        ],
    )
    assert validate_traceability([dispatch]) == []


def test_backup_path_is_outside_repo_and_contains_manifests(built_site):
    work, backup_root, _ = built_site
    assert work.resolve() not in backup_root.resolve().parents
    backup_dir = backup_root / "gaza" / "2026-05-03"
    assert (backup_dir / "index.html").exists()
    assert (backup_dir / "sources_manifest.json").exists()
    assert (backup_dir / "curation_manifest.json").exists()
    assert (backup_dir / "edition_manifest.json").exists()


def test_paid_detail_files_are_not_public(built_site):
    work, _, result = built_site
    public_paths = [path.relative_to(work / "output" / "site").as_posix() for path in (work / "output" / "site").rglob("*") if path.is_file()]
    assert result["paid_detail_excluded_from_public"] is True
    assert not any(path.startswith("detail/") or path.startswith("paid/") for path in public_paths)
    public_text = "\n".join(path.read_text(encoding="utf-8") for path in (work / "output" / "site").rglob("*") if path.suffix in {".html", ".json", ".xml", ".css"})
    assert "output/detail" not in public_text
    assert "output/paid" not in public_text
    assert "cascadia_signal_records" not in public_text


def test_detail_roots_inside_public_site_are_rejected():
    site_root = Path("output") / "site"
    assert ensure_public_detail_separation(site_root, [site_root / "paid"])


def make_pages_repo(path):
    path.mkdir(parents=True)
    git_dir = path / ".git"
    (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "refs" / "heads" / "main").write_text("fake-main-commit\n", encoding="utf-8")
    (path / ".keep").write_text("keep\n", encoding="utf-8")
    return path


def add_shared_dispatch_directory_template(pages_repo: Path) -> None:
    if not (pages_repo / "index.html").exists():
        (pages_repo / "index.html").write_text("<html><body>Legacy root homepage fixture</body></html>", encoding="utf-8")
    directory = pages_repo / "dispatches" / "index.html"
    directory.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for slug, product_name in (
        ("gaza", "Dispatches From Gaza"),
        ("food-line", "Food Line Dispatch"),
        ("care-line", "The Care Line Dispatch"),
    ):
        cards.append(
            '<article class="dispatch-card dispatch-card--featured">'
            f'<h3 class="latest-headline"><a href="/{slug}/editions/2026-05-03/">Old {slug}</a></h3>'
            f'<p class="date-line">{product_name} &middot; May 3, 2026</p>'
            f'<h2>{product_name}</h2><a class="button" href="/{slug}/editions/2026-05-03/">Read latest</a></article>'
        )
    directory.write_text(
        '<!doctype html><html><body><main><div class="directory-list">'
        + "".join(cards)
        + '</div></main><footer><a href="/methodology/">How we work</a> &middot; '
        '<a href="/about/">About this project</a></footer></body></html>',
        encoding="utf-8",
    )


def write_min_food_line_public_edition(
    root: Path,
    edition_date: str,
    *,
    body_html: str = "<html><body>Food Line edition</body></html>",
    manifest_overrides: dict[str, object] | None = None,
) -> Path:
    edition_dir = root / "food-line" / "editions" / edition_date
    edition_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "dispatch_slug": "food-line",
        "edition_date": edition_date,
        "public_rendered": True,
        "edition_mode": "current_update",
        "source_freshness_status": "passed",
        "freshness_window_days": 3,
        "stale_public_story_count": 0,
        "excluded_stale_source_count": 0,
        "stale_source_ids": [],
        "qualified_primary_count": 1,
        "skip_reason": "",
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)
    (edition_dir / "index.html").write_text(body_html, encoding="utf-8")
    (edition_dir / "edition_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (edition_dir / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": f"food-src-{edition_date}", "title": "Source", "url": "https://example.com"}], indent=2),
        encoding="utf-8",
    )
    (edition_dir / "curation_manifest.json").write_text(
        json.dumps([{"story_id": f"food-story-{edition_date}", "source_ids": [f"food-src-{edition_date}"]}], indent=2),
        encoding="utf-8",
    )
    return edition_dir


def write_min_food_line_dispatch_edition(
    root: Path,
    edition_date: str,
) -> Path:
    edition_dir = root / "output" / "dispatches" / "food-line" / "editions" / edition_date
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "index.html").write_text("<html><body>Food Line dispatch edition</body></html>", encoding="utf-8")
    (edition_dir / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "food-line",
                "edition_date": edition_date,
                "public_rendered": True,
                "edition_mode": "current_update",
                "source_freshness_status": "passed",
                "freshness_window_days": 3,
                "stale_public_story_count": 0,
                "excluded_stale_source_count": 0,
                "stale_source_ids": [],
                "qualified_primary_count": 1,
                "skip_reason": "",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition_dir / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": "food-src-2026-06-01", "title": "Source", "url": "https://example.com"}], indent=2),
        encoding="utf-8",
    )
    (edition_dir / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "food-story-2026-06-01", "source_ids": ["food-src-2026-06-01"]}], indent=2),
        encoding="utf-8",
    )
    return edition_dir


def write_min_care_line_public_edition(
    root: Path,
    edition_date: str,
    *,
    body_html: str = "<html><body>Care Line edition</body></html>",
) -> Path:
    edition_dir = root / "care-line" / "editions" / edition_date
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "index.html").write_text(body_html, encoding="utf-8")
    (edition_dir / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "care-line",
                "edition_date": edition_date,
                "public_rendered": True,
                "edition_mode": "current_update",
                "source_freshness_status": "passed",
                "freshness_window_days": 14,
                "stale_public_story_count": 0,
                "excluded_stale_source_count": 0,
                "stale_source_ids": [],
                "qualified_primary_count": 1,
                "skip_reason": "",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition_dir / "source_table.html").write_text("<html><body>source table</body></html>", encoding="utf-8")
    (edition_dir / "claim_ledger.html").write_text("<html><body>claim ledger</body></html>", encoding="utf-8")
    return edition_dir


def write_min_care_line_dispatch_edition(
    root: Path,
    edition_date: str,
) -> Path:
    edition_dir = root / "output" / "dispatches" / "care-line" / "editions" / edition_date
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "index.html").write_text("<html><body>Care Line dispatch edition</body></html>", encoding="utf-8")
    (edition_dir / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "care-line",
                "edition_date": edition_date,
                "public_rendered": True,
                "edition_mode": "current_update",
                "source_freshness_status": "passed",
                "freshness_window_days": 14,
                "stale_public_story_count": 0,
                "excluded_stale_source_count": 0,
                "stale_source_ids": [],
                "qualified_primary_count": 1,
                "skip_reason": "",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition_dir / "source_table.html").write_text("<html><body>source table</body></html>", encoding="utf-8")
    (edition_dir / "claim_ledger.html").write_text("<html><body>claim ledger</body></html>", encoding="utf-8")
    return edition_dir


def test_pages_sync_repair_message_is_explicit_about_resetting_to_origin(tmp_path):
    message = generator.pages_sync_repair_message(tmp_path / "pages", "gh-pages")
    assert "pages_repo_not_synced_with_origin" in message
    assert "Do not run git pull --rebase blindly" in message
    assert "reset the Pages checkout" in message
    assert "origin/gh-pages" in message


def test_ensure_pages_branch_rejects_active_rebase_state(monkeypatch, tmp_path):
    pages_repo = make_pages_repo(tmp_path / "pages")
    monkeypatch.setattr(generator, "git_stdout", lambda args, cwd: "main" if args == ["branch", "--show-current"] else None)
    monkeypatch.setattr(generator, "_pages_repo_active_operation_markers", lambda cwd: ["rebase-merge"])
    monkeypatch.setattr(generator, "_git_porcelain_paths", lambda cwd: [])

    result = generator.ensure_pages_branch(pages_repo, "gh-pages", dry_run=False)

    assert result["errors"]
    assert "pages_repo_has_active_rebase_or_merge_state" in result["errors"][0]


def test_ensure_pages_branch_rejects_pages_repo_that_is_behind_origin(monkeypatch, tmp_path):
    pages_repo = make_pages_repo(tmp_path / "pages")

    def fake_git_stdout(args, cwd):
        if args == ["branch", "--show-current"]:
            return "main"
        if args == ["remote"]:
            return "origin"
        if args == ["rev-parse", "HEAD"]:
            return "local-sha"
        if args == ["rev-parse", "origin/gh-pages"]:
            return "remote-sha"
        return None

    def fake_run_git(args, cwd):
        if args[:1] == ["fetch"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:1] == ["checkout"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args == ["merge-base", "--is-ancestor", "HEAD", "origin/gh-pages"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args == ["merge-base", "--is-ancestor", "origin/gh-pages", "HEAD"]:
            return subprocess.CompletedProcess(args, 1, "", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(generator, "git_stdout", fake_git_stdout)
    monkeypatch.setattr(generator, "git_ref_exists", lambda ref, cwd: True)
    monkeypatch.setattr(generator, "_pages_repo_active_operation_markers", lambda cwd: [])
    monkeypatch.setattr(generator, "_git_porcelain_paths", lambda cwd: [])
    monkeypatch.setattr(generator, "run_git", fake_run_git)

    result = generator.ensure_pages_branch(pages_repo, "gh-pages", dry_run=False)

    assert result["errors"]
    assert "pages_repo_not_synced_with_origin" in result["errors"][0]
    assert "local HEAD is behind origin/gh-pages" in result["errors"][0]


def test_ensure_pages_branch_allows_local_publish_when_fetch_fails(monkeypatch, tmp_path):
    pages_repo = make_pages_repo(tmp_path / "pages")

    def fake_git_stdout(args, cwd):
        if args == ["branch", "--show-current"]:
            return "gh-pages"
        if args == ["remote"]:
            return "origin"
        return None

    def fake_run_git(args, cwd):
        if args[:1] == ["fetch"]:
            return subprocess.CompletedProcess(args, 1, "", "schannel fetch failed")
        if args[:1] == ["checkout"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(generator, "git_stdout", fake_git_stdout)
    monkeypatch.setattr(generator, "git_ref_exists", lambda ref, cwd: ref == "refs/heads/gh-pages")
    monkeypatch.setattr(generator, "_pages_repo_active_operation_markers", lambda cwd: [])
    monkeypatch.setattr(generator, "_git_porcelain_paths", lambda cwd: [])
    monkeypatch.setattr(generator, "run_git", fake_run_git)

    result = generator.ensure_pages_branch(pages_repo, "gh-pages", dry_run=False)

    assert result["errors"] == []
    assert result["checked_out_branch"] == "gh-pages"
    assert result["fetch_attempted"] is True
    assert result["fetched"] is False
    assert any("schannel fetch failed" in warning for warning in result["warnings"])


def test_validate_pages_repo_copy_scope_flags_detail_and_unrelated_changes(monkeypatch, tmp_path):
    pages_repo = make_pages_repo(tmp_path / "pages")
    monkeypatch.setattr(
        generator,
        "_git_status_changed_paths",
        lambda cwd: [
            Path("detail/private.html"),
            Path("gaza/index.html"),
            Path("food-line/index.html"),
            Path("index.html"),
            Path("assets/site.css"),
            Path("CNAME"),
        ],
    )

    errors = generator.validate_pages_repo_copy_scope(pages_repo, ("gaza",))

    assert any("gaza_publish_scope_violation" in error and "detail/private.html" in error for error in errors)
    assert any("unexpected publish changes" in error and "food-line/index.html" in error for error in errors)
    assert any("gaza_publish_scope_violation" in error and "index.html" in error for error in errors)
    assert any("gaza_publish_scope_violation" in error and "assets/site.css" in error for error in errors)
    assert any("gaza_publish_scope_violation" in error and "CNAME" in error for error in errors)


def test_validate_pages_repo_copy_scope_uses_explicit_changed_paths_for_gaza_only(tmp_path, monkeypatch):
    pages_repo = make_pages_repo(tmp_path / "pages")
    monkeypatch.setattr(
        generator,
        "_git_status_changed_paths",
        lambda cwd: [Path("care-line/index.html"), Path("cascadia/editions/2026-05-17/index.html"), Path("assets/site.css")],
    )
    changed_paths = [
        Path("gaza/index.html"),
        Path("gaza/archive.html"),
        Path("gaza/rss.xml"),
        Path("gaza/editions/2026-06-22/index.html"),
    ]

    errors = generator.validate_pages_repo_copy_scope(pages_repo, ("gaza",), changed_paths=changed_paths)

    assert errors == []


def test_gaza_only_dry_run_ignores_preexisting_pages_repo_dirtiness_when_copy_plan_is_scoped(
    built_site, monkeypatch
):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    monkeypatch.setattr(
        generator,
        "_git_status_changed_paths",
        lambda cwd: [
            Path("care-line/index.html"),
            Path("cascadia/editions/2026-05-17/index.html"),
            Path("food-line/editions/2026-06-21/index.html"),
            Path("assets/site.css"),
        ],
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-03",
        expect_dispatches=("gaza",),
        only_dispatches=("gaza",),
    )

    copied = result["files_that_would_be_copied"]
    assert result["ok"] is True
    assert result["paid_detail_excluded_from_public"] is True
    assert copied
    assert any("gaza/editions/2026-05-03/index.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/archive.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/rss.xml" in path.replace("\\", "/") for path in copied)
    assert any("gaza/index.html" in path.replace("\\", "/") for path in copied)
    assert not any("/care-line/" in path.replace("\\", "/") for path in copied)
    assert not any("/cascadia/" in path.replace("\\", "/") for path in copied)
    assert not any("/food-line/" in path.replace("\\", "/") for path in copied)
    assert not any(path.endswith("/CNAME") or path.endswith("\\CNAME") for path in copied)


def test_gaza_only_dry_run_copy_scope_excludes_root_and_other_dispatch_files(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-03",
        expect_dispatches=("gaza",),
        only_dispatches=("gaza",),
    )

    copied = result["files_that_would_be_copied"]
    assert copied
    assert any("/gaza/" in path.replace("\\", "/") for path in copied)
    assert any("gaza/editions/2026-05-03/index.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/archive.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/rss.xml" in path.replace("\\", "/") for path in copied)
    assert any("gaza/index.html" in path.replace("\\", "/") for path in copied)
    assert not any("/american-pressure/" in path.replace("\\", "/") for path in copied)
    assert not any("/care-line/" in path.replace("\\", "/") for path in copied)
    assert not any("/cascadia/" in path.replace("\\", "/") for path in copied)
    assert not any("/food-line/" in path.replace("\\", "/") for path in copied)
    assert not any(path.endswith("/index.html") and "/gaza/" not in path.replace("\\", "/") for path in copied)
    assert not any(path.endswith("/CNAME") or path.endswith("\\CNAME") for path in copied)
    assert not any("/assets/" in path.replace("\\", "/") and "/gaza/" not in path.replace("\\", "/") for path in copied)


def test_validate_pages_copy_parity_detects_public_copy_drift(tmp_path):
    root = tmp_path / "root"
    pages_repo = tmp_path / "pages"
    source_index = root / "output" / "site" / "gaza" / "index.html"
    target_index = pages_repo / "gaza" / "index.html"
    source = root / "output" / "site" / "gaza" / "editions" / "2026-05-07"
    target = pages_repo / "gaza" / "editions" / "2026-05-07"
    source_index.parent.mkdir(parents=True, exist_ok=True)
    source.mkdir(parents=True, exist_ok=True)
    target_index.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    source_index.write_text("source landing", encoding="utf-8")
    target_index.write_text("target landing", encoding="utf-8")
    (source / "index.html").write_text("source edition", encoding="utf-8")
    (target / "index.html").write_text("target edition", encoding="utf-8")
    (root / "output" / "site" / "gaza" / "archive.html").write_text("2026-05-07 archive", encoding="utf-8")
    (root / "output" / "site" / "gaza" / "rss.xml").write_text("2026-05-07 rss", encoding="utf-8")
    (pages_repo / "gaza").mkdir(parents=True, exist_ok=True)
    (pages_repo / "gaza" / "archive.html").write_text("2026-05-07 archive", encoding="utf-8")
    (pages_repo / "gaza" / "rss.xml").write_text("2026-05-07 rss", encoding="utf-8")

    errors = generator.validate_pages_copy_parity(root, pages_repo, "2026-05-07")

    assert any("gaza edition index differs" in error for error in errors)


def test_pages_dry_run_does_not_write_to_pages_repo(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(
        work,
        pages_repo,
        "https://github.com/RedGarland/the-blue-fern-co-dispatches/",
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
    )

    assert result["ok"] is True
    assert result["files_that_would_be_copied"]
    assert not (pages_repo / "index.html").exists()
    assert not (pages_repo / "CNAME").exists()
    assert (pages_repo / ".git").exists()


def test_pages_dry_run_with_new_edition_reports_copies_without_parity_failure(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-03",
        expect_dispatches=("gaza",),
        only_dispatches=("gaza",),
    )

    copied = result["files_that_would_be_copied"]
    assert result["ok"] is True
    assert result["local_pages_copy_ok"] is True
    assert result["errors"] == []
    assert copied
    assert any("gaza/index.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/archive.html" in path.replace("\\", "/") for path in copied)
    assert any("gaza/rss.xml" in path.replace("\\", "/") for path in copied)
    assert any("gaza/editions/2026-05-03/index.html" in path.replace("\\", "/") for path in copied)
    assert not (pages_repo / "gaza" / "index.html").exists()
    assert not (pages_repo / "gaza" / "archive.html").exists()
    assert not (pages_repo / "gaza" / "rss.xml").exists()


def test_pages_copy_creates_cname_and_preserves_git(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    add_shared_dispatch_directory_template(pages_repo)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
    )

    assert result["ok"] is True
    assert (pages_repo / ".git").exists()
    assert (pages_repo / "CNAME").read_text(encoding="utf-8").strip() == CNAME_VALUE
    assert (pages_repo / "index.html").exists()
    assert (pages_repo / "assets" / ROOT_MASTHEAD_ASSET).exists()
    for asset in FAVICON_ASSETS:
        assert (pages_repo / "assets" / asset).exists()
    assert (pages_repo / "gaza" / "editions" / "2026-05-03" / "index.html").exists()
    assert (pages_repo / "cascadia" / "index.html").exists()
    assert (pages_repo / "cascadia" / "editions" / "2026-05-03" / "index.html").exists()


def test_pages_publish_excludes_paid_detail_folders(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=backup_root)

    assert result["paid_detail_excluded_from_public"] is True
    assert not (pages_repo / "paid").exists()
    assert not (pages_repo / "detail").exists()
    assert "output/paid/" in result["files_that_would_be_skipped"]
    assert "output/detail/" in result["files_that_would_be_skipped"]


def add_gaza_site_edition(
    site_root: Path,
    edition_date: str,
    *,
    title: str | None = None,
    summary: str | None = None,
    source_count: int = 1,
    story_count: int = 1,
) -> None:
    edition = site_root / "gaza" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    h1 = title or "Gaza daily"
    (edition / "index.html").write_text(f"<html><body><h1>{h1}</h1></body></html>", encoding="utf-8")
    manifest = {"dispatch_slug": "gaza", "edition_date": edition_date, "source_count": source_count, "story_count": story_count}
    if title is not None:
        manifest["public_archive_title"] = title
    if summary is not None:
        manifest["public_archive_subtitle"] = summary
    (edition / "edition_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_id": f"gaza-src-{index:03d}", "url": "https://example.com/gaza"} for index in range(1, source_count + 1)]),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(
        json.dumps(
            [
                {
                    "story_id": f"gaza-story-{index:03d}",
                    "title": title or "Gaza daily",
                    "summary": summary or "",
                    "source_ids": ["gaza-src-001"],
                }
                for index in range(1, story_count + 1)
            ]
        ),
        encoding="utf-8",
    )
    archive = site_root / "gaza" / "archive.html"
    archive.write_text(archive.read_text(encoding="utf-8") + f"\n{edition_date}\n", encoding="utf-8")


def test_gaza_aggregate_render_preserves_verified_archive_row_and_indent(tmp_path, monkeypatch):
    site_root = tmp_path / "site"
    edition_date = "2026-09-05"
    (site_root / "gaza").mkdir(parents=True)
    (site_root / "gaza" / "archive.html").write_text("bootstrap\n", encoding="utf-8")
    add_gaza_site_edition(
        site_root,
        edition_date,
        title="New Gaza briefing",
        summary="A newly published Gaza briefing.",
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date=edition_date,
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    pages_repo = tmp_path / "bluefern-dispatches-pages"
    gaza = pages_repo / "gaza"
    gaza.mkdir(parents=True)
    incumbent = '      <li class="archive-row archive-row--daily incumbent"><p class="edition-date">2026-09-04</p>incumbent wording</li>'
    archive = f'''<!doctype html>
<html><head><title>Archive</title></head><body>
  <section class="archive-latest" aria-label="Latest archive entry"><p class="edition-date">2026-09-04</p></section>
  <p><a href="/gaza/audio/index.html">Audio</a></p>
  <section class="archive-month"><h2>September 2026</h2>
    <ul class="edition-list archive-list">
{incumbent}
    </ul>
  </section>
</body></html>
'''
    index = '''<!doctype html>
<html><head><title>Gaza</title></head><body>
  <article class="gaza-latest-card"><p class="edition-date">2026-09-04</p><h3>Incumbent</h3><p class="topic-badge topic-badge--gaza">Gaza</p><a class="briefing-card-cta" href="/gaza/editions/2026-09-04/">Read</a></article>
  <ul class="edition-list gaza-readable-list">
    <li class="briefing-row"><a href="/gaza/editions/2026-09-04/"><p class="edition-date">2026-09-04</p>incumbent wording</a></li>
  </ul>
</body></html>
'''
    rss = '''<?xml version="1.0"?><rss><channel>
  <description>Gaza briefings</description>
  <item><title>Old</title><link>https://thebluefernco.com/gaza/editions/2026-09-04/</link><guid>https://thebluefernco.com/gaza/editions/2026-09-04/</guid><description>old</description></item>
</channel></rss>
'''
    (gaza / "archive.html").write_text(archive, encoding="utf-8")
    (gaza / "index.html").write_text(index, encoding="utf-8")
    (gaza / "rss.xml").write_text(rss, encoding="utf-8")

    import bluefern_dispatches.gaza_public_history_reconciliation as reconciliation

    monkeypatch.setattr(reconciliation, "aggregate_history_proof", lambda *args, **kwargs: None)
    wrote = []
    assert generator._gaza_aggregate_render_from_pages_history(
        site_root,
        dispatch,
        edition_date,
        pages_repo,
        dry_run=False,
        wrote=wrote,
    ) is True

    rendered_archive = (site_root / "gaza" / "archive.html").read_text(encoding="utf-8")
    assert incumbent in rendered_archive
    assert "archive-record--briefing" in rendered_archive
    assert rendered_archive.index(edition_date) < rendered_archive.index("2026-09-04")
    assert "\n      \n" not in rendered_archive
    rendered_rss = (site_root / "gaza" / "rss.xml").read_text(encoding="utf-8")
    assert "\n  <item><title>Old</title>" in rendered_rss
    assert "\n  \n" not in rendered_rss


def add_gaza_no_update_status(site_root: Path, edition_date: str, source_count: int = 5) -> None:
    status_dir = site_root / "gaza" / "status" / "no-updates"
    status_dir.mkdir(parents=True, exist_ok=True)
    (status_dir / f"{edition_date}.json").write_text(
        json.dumps(
            {
                "schema_version": "gaza-no-update-status-v1",
                "date": edition_date,
                "classification": "no_publication_needed",
                "message": "No new source-backed Gaza update met publication threshold today.",
                "run_completed_successfully": True,
                "source_count": source_count,
                "public_story_count": 0,
                "run_manifest_path": f"data/dispatches/gaza/editions/{edition_date}/run_manifest.json",
                "collection_report_path": f"data/dispatches/gaza/editions/{edition_date}/collection_report.json",
                "normal_edition_generated": False,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def init_real_git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / ".keep").write_text("keep\n", encoding="utf-8")
    subprocess.run(["git", "add", ".keep"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True, text=True)


def mark_pages_origin_gh_pages(path: Path) -> None:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "update-ref", "refs/remotes/origin/gh-pages", head], cwd=path, check=True)


def add_gaza_historical_catchup_publication(
    public_root: Path,
    *,
    catchup_id: str = "gaza-historical-catchup-synthetic-history",
    publication_date: str = "2026-09-03",
    published_at: str = "2026-09-03T19:54:18Z",
) -> tuple[str, dict[Path, bytes]]:
    public_path = f"gaza/catchups/{catchup_id}/"
    public_url = f"{BASE_URL}/{public_path}"
    package = public_root / public_path
    package.mkdir(parents=True, exist_ok=True)
    candidate_id = "GZ-GAP-SYNTHETIC-HISTORY"
    event_fingerprint = "sha256:" + "c" * 64
    story_id = "gaza-catchup-synthetic-history"
    title = "Recovered Gaza development"
    disclosure = "Recovered through historical review and published retrospectively."
    (package / "index.html").write_text(
        f'<html><body><link rel="canonical" href="{public_url}"><h1>{title}</h1></body></html>',
        encoding="utf-8",
    )
    (package / "edition_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "gaza_historical_catchup_edition_v2",
                "dispatch_slug": "gaza",
                "briefing_type": "historical_catchup",
                "catchup_id": catchup_id,
                "edition_date": publication_date,
                "published_at": published_at,
                "edition_title": title,
                "retrospective_disclosure": disclosure,
                "approval_commit": "a" * 40,
                "approval_path": f"approvals/gaza/{catchup_id}-approval-v2.json",
                "approval_sha256": "b" * 64,
                "source_head": "d" * 40,
                "pages_pre_publish_head": "e" * 40,
                "public_path": public_path,
                "public_url": public_url,
                "public_exposed": True,
                "story_count": 1,
                "source_count": 1,
                "audio_authorized": False,
                "social_authorized": False,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (package / "sources_manifest.json").write_text(
        json.dumps(
            [
                {
                    "historical_candidate_id": candidate_id,
                    "event_fingerprint": event_fingerprint,
                    "canonical_url": "https://example.com/gaza-history",
                    "url": "https://example.com/gaza-history",
                }
            ],
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (package / "curation_manifest.json").write_text(
        json.dumps(
            [
                {
                    "story_id": story_id,
                    "historical_candidate_id": candidate_id,
                    "event_fingerprint": event_fingerprint,
                    "historical_catchup": True,
                    "historical_catchup_id": catchup_id,
                    "included_in_public_summary": True,
                    "public_url": public_url,
                    "title": title,
                }
            ],
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (package / "dedupe_report.json").write_text(
        json.dumps(
            {
                "schema_version": "gaza_historical_catchup_dedupe_v1",
                "catchup_id": catchup_id,
                "publication_date": publication_date,
                "candidate_ids": [candidate_id],
                "event_fingerprints": [event_fingerprint],
                "input_candidate_count": 1,
                "kept_candidate_count": 1,
                "suppressed_candidate_count": 0,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    list_item = (
        f'<li class="historical-catchup"><span class="edition-date">{publication_date}</span>'
        f'<a href="catchups/{catchup_id}/">Historical catch-up / {publication_date} — {title}</a></li>'
    )
    for name in ("index.html", "archive.html"):
        path = public_root / "gaza" / name
        text = path.read_text(encoding="utf-8")
        if '<ul class="edition-list">' in text:
            text = text.replace('<ul class="edition-list">', f'<ul class="edition-list">{list_item}', 1)
        else:
            text = text.replace("</body>", f"{list_item}</body>", 1)
        path.write_text(text, encoding="utf-8")
    rss_path = public_root / "gaza" / "rss.xml"
    rss = rss_path.read_text(encoding="utf-8")
    rss_item = (
        f"<item><title>{title}</title><link>{public_url}</link><guid>{public_url}</guid>"
        f"<pubDate>Thu, 03 Sep 2026 19:54:18 +0000</pubDate><description>{disclosure}</description></item>"
    )
    rss_path.write_text(rss.replace("</channel>", f"{rss_item}</channel>", 1), encoding="utf-8")
    immutable = {path.relative_to(package): path.read_bytes() for path in package.iterdir() if path.is_file()}
    return public_url, immutable


def add_food_line_site_edition(
    site_root: Path,
    edition_date: str,
    *,
    title: str,
    summary: str = "",
    source_count: int = 2,
    story_count: int = 1,
    edition_mode: str = "current_update",
    qualified_primary_count: int | None = None,
) -> None:
    edition = site_root / "food-line" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text(f"<html><body><h1>{title}</h1></body></html>", encoding="utf-8")
    manifest = {
        "dispatch_slug": "food-line",
        "edition_date": edition_date,
        "public_rendered": True,
        "edition_mode": edition_mode,
        "source_freshness_status": "current",
        "freshness_window_days": 3,
        "qualified_primary_count": story_count if qualified_primary_count is None else qualified_primary_count,
        "public_archive_title": title,
        "public_archive_subtitle": summary,
        "source_count": source_count,
        "story_count": story_count,
    }
    (edition / "edition_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_id": f"food-src-{index:03d}", "url": "https://example.com/food"} for index in range(1, source_count + 1)]),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "food-story-001", "title": title, "summary": summary, "public_rendered": True}]),
        encoding="utf-8",
    )


def add_gaza_public_history_surface(
    site_root: Path,
    dates: list[str],
    *,
    archive_dates: list[str] | None = None,
    audio_dates: list[str] | None = None,
) -> None:
    gaza_root = site_root / "gaza"
    gaza_root.mkdir(parents=True, exist_ok=True)
    homepage_items = "".join(
        f'<li class="edition-item"><span class="edition-date">{date_text}</span><a href="editions/{date_text}/">Edition</a></li>'
        for date_text in dates
    )
    (gaza_root / "index.html").write_text(f'<html><body><ul class="edition-list">{homepage_items}</ul></body></html>', encoding="utf-8")
    archive_source_dates = archive_dates if archive_dates is not None else dates
    archive_links = "".join(f'<a href="editions/{date_text}/">{date_text}</a>' for date_text in archive_source_dates)
    (gaza_root / "archive.html").write_text(f"<html><body>{archive_links}</body></html>", encoding="utf-8")
    rss_items = "".join(f"<item><link>https://dispatches.thebluefernco.com/gaza/editions/{date_text}/</link></item>" for date_text in archive_source_dates)
    (gaza_root / "rss.xml").write_text(f"<rss><channel>{rss_items}</channel></rss>", encoding="utf-8")
    edition_dates = audio_dates or archive_source_dates
    audio_root = gaza_root / "audio"
    audio_root.mkdir(parents=True, exist_ok=True)
    audio_index_items = "".join(
        f'<li class="gaza-audio-index-row"><span class="gaza-audio-index-date"><strong>{date_text}</strong></span>'
        f'<span class="gaza-audio-index-transcript"><a href="/gaza/audio/{date_text}-transcript.html">Transcript</a></span></li>'
        for date_text in edition_dates
    )
    (audio_root / "index.html").write_text(f"<html><body><ul>{audio_index_items}</ul></body></html>", encoding="utf-8")
    podcast_items = "".join(
        f"<item><link>https://dispatches.thebluefernco.com/gaza/audio/{date_text}-transcript.html</link>"
        f"<guid>https://dispatches.thebluefernco.com/gaza/audio/{date_text}-transcript.html</guid></item>"
        for date_text in edition_dates
    )
    podcast_xml = f"<rss><channel>{podcast_items}</channel></rss>"
    (audio_root / "podcast.xml").write_text(podcast_xml, encoding="utf-8")
    (gaza_root / "podcast.xml").write_text(podcast_xml, encoding="utf-8")
    for date_text in sorted(set(dates) | set(archive_source_dates)):
        edition = gaza_root / "editions" / date_text
        edition.mkdir(parents=True, exist_ok=True)
        (edition / "index.html").write_text(f"<html><body>Gaza daily {date_text}</body></html>", encoding="utf-8")
        (edition / "edition_manifest.json").write_text(
            json.dumps({"dispatch_slug": "gaza", "edition_date": date_text, "source_count": 1, "story_count": 1}),
            encoding="utf-8",
        )
        (edition / "sources_manifest.json").write_text(
            json.dumps([{"source_id": "gaza-src-001", "url": "https://example.com/gaza"}]),
            encoding="utf-8",
        )
        (edition / "curation_manifest.json").write_text(
            json.dumps([{"story_id": "gaza-story-001", "source_ids": ["gaza-src-001"]}]),
            encoding="utf-8",
        )
    for date_text in edition_dates:
        (audio_root / f"{date_text}-transcript.html").write_text(f"<html>{date_text}</html>", encoding="utf-8")


def test_later_gaza_daily_regeneration_preserves_historical_catchup_union(tmp_path: Path) -> None:
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    add_gaza_public_history_surface(pages_root, ["2026-09-03", "2026-09-02", "2026-08-29"])
    add_gaza_public_history_surface(site_root, [])
    for edition_date in (
        "2026-08-23",
        "2026-08-24",
        "2026-08-25",
        "2026-08-26",
        "2026-08-27",
        "2026-08-28",
        "2026-08-29",
        "2026-09-02",
        "2026-09-03",
    ):
        add_gaza_site_edition(pages_root, edition_date)
    public_url, immutable_before = add_gaza_historical_catchup_publication(pages_root)
    second_public_url, second_immutable_before = add_gaza_historical_catchup_publication(
        pages_root,
        catchup_id="gaza-historical-catchup-second",
        publication_date="2026-09-02",
        published_at="2026-09-02T20:00:00Z",
    )
    for name in ("index.html", "archive.html", "rss.xml"):
        assert "gaza-historical-catchup-synthetic-history" in (pages_root / "gaza" / name).read_text(encoding="utf-8")
        assert "gaza-historical-catchup-second" in (pages_root / "gaza" / name).read_text(encoding="utf-8")

    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-09-04",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    add_gaza_site_edition(site_root, "2026-09-04")
    daily_dates = generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root)
    first = {
        "index.html": generator.render_dispatch_index_for_dates(dispatch, daily_dates, site_root),
        "archive.html": generator.render_archive_for_dates(dispatch, daily_dates, site_root),
        "rss.xml": generator.render_rss_for_dates(dispatch, daily_dates, site_root),
    }
    for name, text in first.items():
        (site_root / "gaza" / name).write_text(text, encoding="utf-8")
        assert "gaza-historical-catchup-synthetic-history" in text

    add_gaza_site_edition(site_root, "2026-09-05")
    daily_dates = generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root)
    dispatch = DispatchConfig(**{**dispatch.__dict__, "edition_date": "2026-09-05"})
    second = {
        "index.html": generator.render_dispatch_index_for_dates(dispatch, daily_dates, site_root),
        "archive.html": generator.render_archive_for_dates(dispatch, daily_dates, site_root),
        "rss.xml": generator.render_rss_for_dates(dispatch, daily_dates, site_root),
    }
    replay = {
        "index.html": generator.render_dispatch_index_for_dates(dispatch, daily_dates, site_root),
        "archive.html": generator.render_archive_for_dates(dispatch, daily_dates, site_root),
        "rss.xml": generator.render_rss_for_dates(dispatch, daily_dates, site_root),
    }

    assert second == replay
    assert '<article class="gaza-latest-card">' in second["index.html"]
    assert '<p class="edition-date">2026-09-05</p>' in second["index.html"]
    assert '<h3>Gaza daily</h3>' in second["index.html"]
    assert 'href="editions/2026-09-05/">Read briefing</a>' in second["index.html"]
    assert "Read the latest readable update" not in second["index.html"]
    assert len(set(re.findall(r'editions/(\d{4}-\d{2}-\d{2})/', second["index.html"]))) == 8
    assert "gaza-historical-catchup-synthetic-history" in second["index.html"]
    assert "gaza-historical-catchup-second" in second["index.html"]
    assert "2026-08-24" in second["archive.html"]
    assert "2026-08-23" not in second["index.html"]
    assert second["archive.html"].count('href="catchups/gaza-historical-catchup-synthetic-history/"') == 2
    assert second["archive.html"].count('href="catchups/gaza-historical-catchup-second/"') == 2
    assert second["rss.xml"].count(public_url) == 2
    assert second["rss.xml"].count(second_public_url) == 2
    for edition_date in ("2026-08-29", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-05"):
        assert edition_date in second["archive.html"]
        assert edition_date in second["rss.xml"]
    package = pages_root / "gaza" / "catchups" / "gaza-historical-catchup-synthetic-history"
    assert {path.relative_to(package): path.read_bytes() for path in package.iterdir() if path.is_file()} == immutable_before
    second_package = pages_root / "gaza" / "catchups" / "gaza-historical-catchup-second"
    assert {path.relative_to(second_package): path.read_bytes() for path in second_package.iterdir() if path.is_file()} == second_immutable_before


def test_gaza_historical_catchup_discovery_rejects_unsanctioned_directory(tmp_path: Path) -> None:
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    arbitrary = pages_root / "gaza" / "catchups" / "gaza-historical-catchup-arbitrary"
    arbitrary.mkdir(parents=True)
    (arbitrary / "index.html").write_text("<html>not an approved package</html>", encoding="utf-8")

    assert generator.discover_gaza_historical_catchups(site_root, pages_repo=pages_root) == []


def add_cascadia_site_edition(site_root: Path, edition_date: str) -> None:
    end = date.fromisoformat(edition_date)
    start = end - timedelta(days=6)
    coverage_label = f"{start.strftime('%b')} {start.day}–{end.strftime('%b')} {end.day}, {end.year}"
    edition = site_root / "cascadia" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text("<html><body>Cascadia weekly</body></html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "cascadia",
                "edition_date": edition_date,
                "briefing_type": "weekly",
                "cadence": "weekly",
                "edition_type": "weekly",
                "coverage_start": start.isoformat(),
                "coverage_end": edition_date,
                "coverage_label": coverage_label,
                "public_coverage_label": coverage_label,
                "public_coverage_range": {
                    "coverage_start": start.isoformat(),
                    "coverage_end": edition_date,
                },
                "week_label": f"{end.isocalendar().year}-W{end.isocalendar().week:02d}",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text("[]", encoding="utf-8")
    (edition / "curation_manifest.json").write_text("[]", encoding="utf-8")


def add_american_pressure_site_edition(site_root: Path, edition_date: str) -> None:
    end = date.fromisoformat(edition_date)
    start = end - timedelta(days=6)
    display = f"{start.strftime('%B')} {start.day}–{end.strftime('%B')} {end.day}, {end.year}"
    edition = site_root / "american-pressure" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text("<html><body>American Pressure weekly</body></html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "american-pressure",
                "edition_date": edition_date,
                "source_count": 3,
                "story_count": 2,
                "week_start_date": start.isoformat(),
                "week_end_date": edition_date,
                "display_date_range": display,
            }
        ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_id": "ap-src-001", "url": "https://example.com/source-1"}]),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(json.dumps([{"story_id": "ap-story-001"}]), encoding="utf-8")
    archive = site_root / "american-pressure" / "archive.html"
    archive.write_text(archive.read_text(encoding="utf-8") + f"\n{edition_date}\n", encoding="utf-8")


def add_invalid_american_pressure_site_edition(site_root: Path, edition_date: str) -> None:
    edition = site_root / "american-pressure" / "editions" / edition_date
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text("<html><body>Invalid American Pressure weekly</body></html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "american-pressure",
                "edition_date": edition_date,
                "source_count": 2,
                "story_count": 2,
                "errors": [],
            }
        ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_id": "ap-src-invalid", "url": "https://example.com/source-invalid"}]),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(json.dumps({"stories": [{"story_id": "ap-story-invalid"}]}), encoding="utf-8")


def test_gaza_expect_date_does_not_require_same_date_cascadia(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    add_shared_dispatch_directory_template(pages_repo)
    add_gaza_site_edition(site_root, "2026-05-09")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-09",
        expect_dispatches=("gaza",),
    )

    assert result["ok"] is True
    assert (pages_repo / "gaza" / "editions" / "2026-05-09" / "index.html").exists()
    assert not (pages_repo / "cascadia" / "editions" / "2026-05-09" / "index.html").exists()
    assert not any("expected Cascadia" in error for error in result["errors"])


def test_gaza_expect_date_reports_gaza_missing_only(built_site):
    work, _, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = work / "bluefern-dispatches-pages"
    pages_repo.mkdir()
    (pages_repo / ".git").mkdir()
    (pages_repo / "CNAME").write_text(f"{CNAME_VALUE}\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html></html>", encoding="utf-8")
    (pages_repo / "gaza").mkdir()
    (pages_repo / "gaza" / "archive.html").write_text("2026-05-09", encoding="utf-8")
    add_gaza_site_edition(site_root, "2026-05-09")

    errors = validate_pages_repo_after_copy(
        pages_repo,
        site_root,
        "2026-05-09",
        expect_dispatches=("gaza",),
    )

    assert "expected Gaza edition missing: 2026-05-09" in errors
    assert not any("Cascadia" in error for error in errors)


def test_legacy_full_site_expectation_still_checks_same_date_dispatches(built_site):
    work, _, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = work / "bluefern-dispatches-pages"
    pages_repo.mkdir()
    (pages_repo / ".git").mkdir()
    (pages_repo / "CNAME").write_text(f"{CNAME_VALUE}\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html></html>", encoding="utf-8")
    (pages_repo / "gaza").mkdir()
    (pages_repo / "gaza" / "archive.html").write_text("2026-05-10", encoding="utf-8")
    add_gaza_site_edition(site_root, "2026-05-10")
    add_cascadia_site_edition(site_root, "2026-05-10")

    errors = validate_pages_repo_after_copy(pages_repo, site_root, "2026-05-10")

    assert "expected Cascadia edition missing: 2026-05-10" in errors


def test_cascadia_expect_date_does_not_require_same_date_gaza(built_site):
    work, _, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = work / "bluefern-dispatches-pages"
    pages_repo.mkdir()
    (pages_repo / ".git").mkdir()
    (pages_repo / "CNAME").write_text(f"{CNAME_VALUE}\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html></html>", encoding="utf-8")
    (pages_repo / "gaza").mkdir()
    (pages_repo / "gaza" / "archive.html").write_text("", encoding="utf-8")
    add_gaza_site_edition(site_root, "2026-05-10")
    add_cascadia_site_edition(site_root, "2026-05-10")

    pre_errors, _ = validate_pages_publish(
        work,
        site_root,
        pages_repo,
        require_git=False,
        expect_date="2026-05-10",
        expect_dispatches=("cascadia",),
    )
    (pages_repo / "cascadia" / "editions" / "2026-05-10").mkdir(parents=True)
    (pages_repo / "cascadia" / "editions" / "2026-05-10" / "index.html").write_text("weekly", encoding="utf-8")
    post_errors = validate_pages_repo_after_copy(
        pages_repo,
        site_root,
        "2026-05-10",
        expect_dispatches=("cascadia",),
        only_dispatches=("cascadia",),
    )

    assert pre_errors == []
    assert post_errors == []


def test_cascadia_expect_date_reports_cascadia_missing_only(built_site):
    work, _, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = work / "bluefern-dispatches-pages"
    pages_repo.mkdir()
    (pages_repo / ".git").mkdir()
    (pages_repo / "CNAME").write_text(f"{CNAME_VALUE}\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html></html>", encoding="utf-8")
    (pages_repo / "gaza").mkdir()
    (pages_repo / "gaza" / "archive.html").write_text("", encoding="utf-8")
    add_cascadia_site_edition(site_root, "2026-05-10")

    errors = validate_pages_repo_after_copy(
        pages_repo,
        site_root,
        "2026-05-10",
        expect_dispatches=("cascadia",),
    )

    assert "expected Cascadia edition missing: 2026-05-10" in errors
    assert not any("Gaza edition missing" in error for error in errors)


def test_expect_dispatch_all_expands_to_full_site_expectation():
    assert normalize_expect_dispatches(("all",)) == ("gaza", "cascadia", "american-pressure", "food-line", "care-line")


def test_american_pressure_expect_date_does_not_require_same_date_cascadia_or_gaza(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    add_american_pressure_site_edition(site_root, "2026-05-09")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-09",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    assert (pages_repo / "american-pressure" / "editions" / "2026-05-09" / "index.html").exists()
    assert not any("expected Gaza" in error or "expected Cascadia" in error for error in result["errors"])


def test_american_pressure_only_dispatch_expect_date_uses_public_cutoff(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    # Seed stale future folders that should not become latest public metadata.
    add_american_pressure_site_edition(site_root, "2026-05-09")
    add_american_pressure_site_edition(site_root, "2026-05-16")
    add_american_pressure_site_edition(site_root, "2026-05-19")
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-09",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    assert not (pages_repo / "american-pressure" / "editions" / "2026-05-16" / "index.html").exists()
    assert not (pages_repo / "american-pressure" / "editions" / "2026-05-19" / "index.html").exists()


def test_expect_date_rejects_mismatched_selected_public_url_date(built_site, monkeypatch):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    real_build_site = build_site

    def fake_build_site(*args, **kwargs):
        result = real_build_site(*args, **kwargs)
        result["public_urls"] = [
            "https://dispatches.thebluefernco.com/american-pressure/editions/2026-05-24/"
        ]
        return result

    monkeypatch.setattr("bluefern_dispatches.generator.build_site", fake_build_site)
    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is False
    assert any("expected american-pressure edition date 2026-05-23" in err for err in result["errors"])


def test_targeted_american_pressure_publish_copies_expected_date_to_pages_repo(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    repo = Path(__file__).parent.parent
    src_dispatch_edition = repo / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    dst_dispatch_edition = work / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    if src_dispatch_edition.exists():
        shutil.copytree(src_dispatch_edition, dst_dispatch_edition, dirs_exist_ok=True)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    assert (pages_repo / "american-pressure" / "editions" / "2026-05-23" / "index.html").exists()


def test_american_pressure_only_dispatch_does_not_modify_gaza_or_cascadia_pages(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    repo = Path(__file__).parent.parent
    src_dispatch_edition = repo / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    dst_dispatch_edition = work / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    if src_dispatch_edition.exists():
        shutil.copytree(src_dispatch_edition, dst_dispatch_edition, dirs_exist_ok=True)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    copied = result["files_copied"]
    assert copied
    assert not any("\\gaza\\" in path.lower() or "/gaza/" in path.lower() for path in copied)
    assert not any("\\cascadia\\" in path.lower() or "/cascadia/" in path.lower() for path in copied)


def test_dry_run_reports_same_selected_ap_date_as_real_publish(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    repo = Path(__file__).parent.parent
    src_dispatch_edition = repo / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    dst_dispatch_edition = work / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    if src_dispatch_edition.exists():
        shutil.copytree(src_dispatch_edition, dst_dispatch_edition, dirs_exist_ok=True)

    dry = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )
    real = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert dry["ok"] is True
    assert real["ok"] is True
    dry_dates = sorted(
        {
            url.rstrip("/").split("/")[-1]
            for url in dry["build"]["public_urls"]
            if "/american-pressure/editions/" in url
        }
    )
    real_dates = sorted(
        {
            url.rstrip("/").split("/")[-1]
            for url in real["build"]["public_urls"]
            if "/american-pressure/editions/" in url
        }
    )
    assert dry_dates == ["2026-05-23"]
    assert real_dates == ["2026-05-23"]


def test_american_pressure_index_excludes_invalid_later_edition(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    add_american_pressure_site_edition(site_root, "2026-05-16")
    add_invalid_american_pressure_site_edition(site_root, "2026-05-18")
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    index = read(site_root / "american-pressure" / "index.html")
    archive = read(site_root / "american-pressure" / "archive.html")
    assert "2026-05-16" in index and "2026-05-18" not in index
    assert "2026-05-16" in archive and "2026-05-18" not in archive


def test_publish_pages_copies_american_pressure_dashboard_file(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    dashboard = site_root / "american-pressure" / "dashboard" / "index.html"
    dashboard.parent.mkdir(parents=True, exist_ok=True)
    dashboard.write_text("American Pressure Dashboard / 2026-05-09", encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    assert (pages_repo / "american-pressure" / "dashboard" / "index.html").exists()


def test_publish_pages_copies_american_pressure_map_files(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    map_dir = site_root / "american-pressure" / "map"
    map_dir.mkdir(parents=True, exist_ok=True)
    (map_dir / "index.html").write_text("American Pressure Map", encoding="utf-8")
    (map_dir / "map_data.json").write_text(json.dumps({"pins": [], "needs_location": []}), encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    assert (pages_repo / "american-pressure" / "map" / "index.html").exists()
    assert (pages_repo / "american-pressure" / "map" / "map_data.json").exists()


def test_pages_publish_copies_gaza_audio_and_feed_artifacts(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "index.html").write_text("<html>Root home</html>", encoding="utf-8")
    (pages_repo / "CNAME").write_text(CNAME_VALUE + "\n", encoding="utf-8")
    gaza_audio_dir = site_root / "gaza" / "audio"
    gaza_audio_dir.mkdir(parents=True, exist_ok=True)
    (gaza_audio_dir / "index.html").write_text("<html>Audio archive</html>", encoding="utf-8")
    (gaza_audio_dir / "2026-05-31-transcript.html").write_text("<html>Transcript</html>", encoding="utf-8")
    (site_root / "gaza" / "podcast.xml").write_text("<rss/>", encoding="utf-8")
    (site_root / "gaza" / "flash-briefing.json").write_text("[]", encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
    )

    assert result["ok"] is True
    assert (pages_repo / "gaza" / "audio" / "index.html").exists()
    assert (pages_repo / "gaza" / "audio" / "2026-05-31-transcript.html").exists()
    assert (pages_repo / "gaza" / "podcast.xml").exists()
    assert (pages_repo / "gaza" / "flash-briefing.json").exists()
    assert (pages_repo / "index.html").read_text(encoding="utf-8") == "<html>Root home</html>"
    assert (pages_repo / "CNAME").read_text(encoding="utf-8").strip() == CNAME_VALUE
    assert not (pages_repo / "detail").exists()
    assert not (pages_repo / "paid").exists()
    assert "output/paid/" in result["files_that_would_be_skipped"]
    assert "output/detail/" in result["files_that_would_be_skipped"]


def test_gaza_scoped_publish_pins_requested_date_across_utc_rollover(built_site, monkeypatch):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "index.html").write_text("<html>Root home</html>", encoding="utf-8")
    (pages_repo / "CNAME").write_text(CNAME_VALUE + "\n", encoding="utf-8")
    dispatch_root = work / "output" / "dispatches"
    (dispatch_root / "gaza").mkdir(parents=True, exist_ok=True)
    (dispatch_root / "gaza" / "archive.html").write_text("<html>Gaza archive</html>", encoding="utf-8")
    add_gaza_site_edition(dispatch_root, "2026-05-03")
    monkeypatch.delenv("BLUEFERN_SEED_EDITION_DATE", raising=False)

    class AfterMidnightUtc(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = cls(2026, 5, 4, 0, 30, tzinfo=generator.timezone.utc)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(generator, "datetime", AfterMidnightUtc)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-03",
        expect_dispatches=("gaza",),
        only_dispatches=("gaza",),
    )

    assert result["ok"] is True, result["errors"]
    assert (work / "output" / "site" / "gaza" / "editions" / "2026-05-03" / "index.html").exists()
    assert not (work / "output" / "site" / "gaza" / "editions" / "2026-05-04").exists()
    assert (pages_repo / "gaza" / "editions" / "2026-05-03" / "index.html").exists()
    assert not (pages_repo / "gaza" / "editions" / "2026-05-04").exists()
    assert all("/gaza/editions/2026-05-04/" not in url for url in result["build"]["public_urls"])
    assert "2026-05-04" not in (pages_repo / "gaza" / "archive.html").read_text(encoding="utf-8")
    assert "2026-05-04" not in (pages_repo / "gaza" / "rss.xml").read_text(encoding="utf-8")


def test_gaza_pages_scope_excludes_public_editions_after_requested_date(tmp_path):
    site_root = tmp_path / "site"
    (site_root / "gaza").mkdir(parents=True, exist_ok=True)
    (site_root / "gaza" / "archive.html").write_text("<html>Gaza archive</html>", encoding="utf-8")
    add_gaza_site_edition(site_root, "2026-08-29")
    add_gaza_site_edition(site_root, "2026-08-30")

    files = generator.collect_public_site_files(
        site_root,
        only_dispatches=("gaza",),
        public_max_dates={"gaza": "2026-08-29"},
    )
    relative_paths = {path.relative_to(site_root).as_posix() for path in files}

    assert "gaza/editions/2026-08-29/index.html" in relative_paths
    assert not any(path.startswith("gaza/editions/2026-08-30/") for path in relative_paths)


def test_pages_publish_rejects_gaza_history_shrink_on_archive_and_audio_surfaces(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(site_root, ["2026-07-04"])
    add_gaza_site_edition(site_root, "2026-07-04")
    add_gaza_public_history_surface(pages_repo, ["2026-07-03", "2026-07-04"])
    add_gaza_site_edition(pages_repo, "2026-07-03")
    add_gaza_site_edition(pages_repo, "2026-07-04")
    add_gaza_historical_catchup_publication(
        pages_repo,
        catchup_id="gaza-historical-catchup-history-guard",
        publication_date="2026-07-03",
        published_at="2026-07-03T20:00:00Z",
    )
    backup_root = work / "backups"

    def fake_build_site(*args, **kwargs):
        return {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-07-04"}],
        }

    monkeypatch.setattr(generator, "build_site", fake_build_site)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
    )

    assert result["ok"] is False
    assert any("gaza public history shrink detected" in error for error in result["errors"])
    assert any(item["surface"] == "gaza/archive.html" and item["dropped_dates"] == ["2026-07-03"] for item in result["gaza_public_surface_history"])
    assert any(
        item["surface"] == "gaza/archive.html"
        and item["dropped_catchups"] == ["gaza-historical-catchup-history-guard"]
        for item in result["gaza_public_surface_history"]
    )
    assert any(
        item["surface"] == "gaza/index.html"
        and item["dropped_catchups"] == ["gaza-historical-catchup-history-guard"]
        for item in result["gaza_public_surface_history"]
    )
    assert any(
        item["surface"] == "gaza/rss.xml"
        and item["dropped_catchups"] == ["gaza-historical-catchup-history-guard"]
        for item in result["gaza_public_surface_history"]
    )
    assert any(item["surface"] == "gaza/audio/index.html" and item["dropped_dates"] == ["2026-07-03"] for item in result["gaza_public_surface_history"])


def test_pages_publish_preserves_gaza_audio_history_from_explicit_pages_repo_when_source_has_no_audio(
    tmp_path,
    monkeypatch,
):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    site_dates = [
        "2026-08-17",
        "2026-08-07",
        "2026-08-05",
        "2026-08-04",
        "2026-08-03",
        "2026-08-01",
        "2026-07-31",
        "2026-07-30",
        "2026-07-29",
        "2026-07-28",
    ]
    homepage_items = "".join(
        f'<li class="edition-item"><span class="edition-date">{date_text}</span><a href="editions/{date_text}/">Edition</a></li>'
        for date_text in site_dates
    )
    gaza_root = site_root / "gaza"
    gaza_root.mkdir(parents=True, exist_ok=True)
    (gaza_root / "archive.html").write_text("", encoding="utf-8")
    (gaza_root / "index.html").write_text(f'<html><body><ul class="edition-list">{homepage_items}</ul></body></html>', encoding="utf-8")
    for date_text in site_dates:
        add_gaza_site_edition(site_root, date_text)
    archive_links = "".join(f'<a href="editions/{date_text}/">{date_text}</a>' for date_text in site_dates)
    (gaza_root / "archive.html").write_text(f"<html><body>{archive_links}</body></html>", encoding="utf-8")
    rss_items = "".join(f"<item><link>https://dispatches.thebluefernco.com/gaza/editions/{date_text}/</link></item>" for date_text in site_dates)
    (gaza_root / "rss.xml").write_text(f"<rss><channel>{rss_items}</channel></rss>", encoding="utf-8")
    add_gaza_public_history_surface(
        pages_repo,
        site_dates,
        archive_dates=site_dates,
        audio_dates=site_dates,
    )
    audio_root = pages_repo / "gaza" / "audio"
    audio_root.mkdir(parents=True, exist_ok=True)
    backup_root = work / "backups"

    def fake_build_site(*args, **kwargs):
        return {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-07"}],
        }

    monkeypatch.setattr(generator, "build_site", fake_build_site)
    monkeypatch.setattr(
        generator,
        "refresh_shared_release_surfaces_from_pages_inventory",
        lambda *args, **kwargs: {
            "ok": True,
            "refreshed": True,
            "target_dispatch": "gaza",
            "public_url": "/gaza/editions/2026-08-17/",
            "edition_date": "2026-08-17",
            "title": "Dispatches From Gaza",
            "source_count": 1,
            "message": "shared homepage refreshed from Pages inventory",
        },
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
        shared_homepage_dispatch="gaza",
    )

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert any(item["surface"] == "gaza/audio/index.html" and not item["dropped_dates"] for item in result["gaza_public_surface_history"])


def test_pages_publish_allows_normal_gaza_homepage_rotation(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(site_root, [
        "2026-07-04",
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(site_root, "2026-07-04")
    add_gaza_public_history_surface(pages_repo, [
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
        "2026-06-24",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(pages_repo, "2026-07-04")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-07-04"}],
        },
    )

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert result["gaza_homepage_recent_edition_guard"]["added_dates"] == ["2026-07-04"]
    assert result["gaza_homepage_recent_edition_guard"]["removed_dates"] == ["2026-06-24"]


def test_pages_publish_allows_gaza_homepage_rotation_with_multiple_rolloff_dates(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(
        site_root,
        [
            "2026-08-07",
            "2026-08-05",
            "2026-08-04",
            "2026-08-03",
            "2026-08-01",
            "2026-07-31",
            "2026-07-30",
            "2026-07-29",
            "2026-07-28",
            "2026-07-27",
        ],
        archive_dates=["2026-08-07"],
        audio_dates=["2026-08-07"],
    )
    add_gaza_site_edition(site_root, "2026-08-07")
    add_gaza_public_history_surface(
        pages_repo,
        [
            "2026-07-31",
            "2026-07-30",
            "2026-07-29",
            "2026-07-28",
            "2026-07-27",
            "2026-07-26",
            "2026-07-25",
            "2026-07-24",
            "2026-07-23",
            "2026-07-22",
        ],
        archive_dates=["2026-08-07"],
        audio_dates=["2026-08-07"],
    )
    add_gaza_site_edition(pages_repo, "2026-08-07")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-07"}],
        },
    )

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert len(result["gaza_homepage_recent_edition_guard"]["removed_dates"]) > 1
    assert result["gaza_homepage_recent_edition_guard"]["latest_expected_date"] == "2026-08-07"


def test_pages_publish_rejects_sparse_gaza_homepage_collapse(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(site_root, ["2026-07-04", "2026-07-03"], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(site_root, "2026-07-04")
    add_gaza_public_history_surface(pages_repo, [
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
        "2026-06-24",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(pages_repo, "2026-07-04")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-07-04"}],
        },
    )

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is False
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "blocked"
    assert any("recent-editions list below minimum" in reason for reason in result["gaza_homepage_recent_edition_guard"]["reasons"])
    assert any("gaza homepage recent-editions guard blocked publish" in error for error in result["errors"])


def test_pages_publish_rejects_gaza_homepage_missing_latest_expected_date(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(site_root, [
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
        "2026-06-24",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(site_root, "2026-07-04")
    add_gaza_public_history_surface(pages_repo, [
        "2026-07-04",
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(pages_repo, "2026-07-04")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-07-04"}],
        },
    )

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is False
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "blocked"
    assert any("latest expected edition date" in reason for reason in result["gaza_homepage_recent_edition_guard"]["reasons"])


def test_pages_dry_run_preserves_gaza_pages_recent_editions_when_source_homepage_is_stale(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(
        site_root,
        [
            "2026-09-05",
            "2026-09-04",
            "2026-09-03",
        ],
        archive_dates=["2026-09-05", "2026-09-04", "2026-09-03"],
        audio_dates=["2026-09-05", "2026-09-04", "2026-09-03"],
    )
    add_gaza_public_history_surface(
        pages_repo,
        [
            "2026-09-27",
            "2026-09-26",
            "2026-09-25",
        ],
        archive_dates=["2026-09-27", "2026-09-26", "2026-09-25"],
        audio_dates=["2026-09-05", "2026-09-04", "2026-09-03"],
    )
    add_gaza_site_edition(site_root, "2026-09-05")
    add_gaza_site_edition(pages_repo, "2026-09-27")
    add_gaza_site_edition(pages_repo, "2026-09-26")
    add_gaza_site_edition(pages_repo, "2026-09-25")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-09-27"}],
        },
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=work / "backups",
        only_dispatches=("gaza",),
    )

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert "2026-09-27" in result["gaza_homepage_recent_edition_guard"]["new_dates"]
    assert not any(
        item["surface"] in {"gaza/archive.html", "gaza/rss.xml"} and item["dropped_dates"]
        for item in result["gaza_public_surface_history"]
    )
    assert "2026-09-27" not in (site_root / "gaza" / "index.html").read_text(encoding="utf-8")


def test_pages_publish_uses_explicit_pages_repo_for_gaza_homepage_history(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    prior_dates = [
        "2026-08-05",
        "2026-08-04",
        "2026-08-03",
        "2026-08-01",
        "2026-07-31",
        "2026-07-30",
        "2026-07-29",
        "2026-07-28",
        "2026-07-27",
        "2026-07-26",
    ]
    add_gaza_public_history_surface(site_root, [
        "2026-08-07",
        "2026-08-05",
        "2026-08-04",
        "2026-08-03",
        "2026-08-01",
        "2026-07-31",
        "2026-07-30",
        "2026-07-29",
        "2026-07-28",
        "2026-07-27",
    ], archive_dates=prior_dates, audio_dates=prior_dates)
    add_gaza_site_edition(site_root, "2026-08-07")
    add_gaza_public_history_surface(pages_repo, prior_dates, archive_dates=prior_dates, audio_dates=prior_dates)
    add_gaza_site_edition(pages_repo, "2026-08-05")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-07"}],
        },
    )

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert result["gaza_homepage_recent_edition_guard"]["new_dates"][0] == "2026-08-07"
    assert result["gaza_homepage_recent_edition_guard"]["removed_dates"] == ["2026-07-26"]


def test_pages_publish_allows_gaza_homepage_recent_editions_to_be_shorter_than_limit_when_history_is_valid(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")

    old_dates = [
        "2026-08-18",
        "2026-08-17",
        "2026-08-16",
        "2026-08-15",
        "2026-08-14",
        "2026-08-13",
        "2026-08-12",
        "2026-08-11",
        "2026-08-10",
        "2026-08-09",
    ]
    new_dates = [
        "2026-08-19",
        "2026-08-18",
        "2026-08-17",
        "2026-08-16",
        "2026-08-15",
        "2026-08-14",
    ]
    add_gaza_public_history_surface(site_root, new_dates, archive_dates=new_dates, audio_dates=new_dates)
    add_gaza_site_edition(site_root, "2026-08-19")
    add_gaza_public_history_surface(pages_repo, old_dates, archive_dates=old_dates, audio_dates=old_dates)
    add_gaza_site_edition(pages_repo, "2026-08-18")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-19"}],
        },
    )
    monkeypatch.setattr(generator, "_gaza_public_surface_history_diagnostics", lambda *args, **kwargs: [])

    result = publish_pages(work, pages_repo, None, dry_run=False, commit=False, no_push=True, backup_root=work / "backups", only_dispatches=("gaza",))

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed"
    assert len(result["gaza_homepage_recent_edition_guard"]["new_dates"]) == 6
    assert result["gaza_homepage_recent_edition_guard"]["latest_expected_date"] == "2026-08-19"
    assert "homepage recent-editions list no longer at configured limit" not in " ".join(result["gaza_homepage_recent_edition_guard"]["reasons"])


def test_pages_publish_refreshes_shared_homepage_before_commit(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    backup_root = work / "backups"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text(
        "<!doctype html><html><body><section class=\"section-block\"><div class=\"section-heading\">"
        "<p class=\"eyebrow\">The current edition desk</p><h2>Latest published developments</h2></div>"
        "<div class=\"edition-grid\"><article class=\"edition-card edition-card--gaza\"><p class=\"topic-badge "
        "topic-badge--gaza\">GAZA</p><h3><a href=\"/gaza/editions/2026-08-05/\">Stale Gaza headline</a></h3>"
        "<p class=\"edition-source\">Dispatches From Gaza &middot; August 5, 2026</p><p class=\"edition-provenance\">"
        "Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article>"
        "<article class=\"edition-card edition-card--food-line\"><p class=\"topic-badge topic-badge--food-line\">FOOD LINE</p>"
        "<h3><a href=\"/food-line/editions/2026-08-05/\">North Carolina food pantries report rising demand amid SNAP cuts</a></h3>"
        "<p class=\"edition-source\">Food Line Dispatch &middot; August 5, 2026</p><p class=\"edition-provenance\">"
        "Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article>"
        "<article class=\"edition-card edition-card--care-line\"><p class=\"topic-badge topic-badge--care-line\">CARE LINE</p>"
        "<h3><a href=\"/care-line/editions/2026-08-05/\">Miles Hospital proposes closing its labor and delivery center</a></h3>"
        "<p class=\"edition-source\">Care Line &middot; August 5, 2026</p><p class=\"edition-provenance\">"
        "Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article></div></section>"
        "<section class=\"section-block\"><div class=\"section-heading\"><p class=\"eyebrow\">Reporting now</p>"
        "<h2>Active dispatches</h2><p>Three active public products are publishing source-backed briefings for public reading.</p></div>"
        "<div class=\"active-grid\"><article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p>"
        "<p class=\"latest-label\">Latest public development</p><h3 class=\"latest-headline\"><a href=\"/gaza/editions/2026-08-05/\">Stale Gaza headline</a></h3>"
        "<p class=\"date-line\">Dispatches From Gaza &middot; August 5, 2026 &middot; 6:00 AM PT</p><p class=\"edition-provenance\">"
        "Based on public source reporting</p><h2>Dispatches From Gaza</h2><p class=\"card-description\">Daily source-backed reporting from Gaza.</p>"
        "<p class=\"cadence\">Daily</p><div class=\"card-actions\"><a class=\"button\" href=\"/gaza/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/gaza/archive.html\">Archive</a><a class=\"support-link\" href=\"/gaza/audio/index.html\">Audio</a>"
        "<a class=\"support-link\" href=\"/gaza/rss.xml\">Feed</a><a class=\"support-link\" href=\"/gaza/podcast.xml\">Podcast</a></div></article>"
        "<article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p><p class=\"latest-label\">Latest public development</p>"
        "<h3 class=\"latest-headline\"><a href=\"/food-line/editions/2026-08-05/\">Superior food pantry closes after more than 30 years</a></h3>"
        "<p class=\"date-line\">Food Line Dispatch &middot; August 5, 2026</p><p class=\"edition-provenance\">Based on public source reporting</p>"
        "<h2>Food Line Dispatch</h2><p class=\"card-description\">Source-backed reporting on food-access pressure and household strain.</p>"
        "<p class=\"cadence\">Daily</p><div class=\"card-actions\"><a class=\"button\" href=\"/food-line/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/food-line/archive.html\">Archive</a><a class=\"support-link\" href=\"/food-line/audio/index.html\">Audio</a>"
        "<a class=\"support-link\" href=\"/food-line/podcast.xml\">Podcast</a><a class=\"support-link\" href=\"/food-line/map/index.html\">Map</a></div></article>"
        "<article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p><p class=\"latest-label\">Latest public development</p>"
        "<h3 class=\"latest-headline\"><a href=\"/care-line/editions/2026-08-05/\">Miles Hospital proposes closing its labor and delivery center</a></h3>"
        "<p class=\"date-line\">Care Line &middot; August 5, 2026</p><p class=\"edition-provenance\">Based on public source reporting</p>"
        "<h2>The Care Line Dispatch</h2><p class=\"card-description\">Source-backed reporting on healthcare-access pressure and service strain.</p>"
        "<p class=\"cadence\">Current public updates</p><div class=\"card-actions\"><a class=\"button\" href=\"/care-line/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/care-line/archive.html\">Archive</a><a class=\"support-link\" href=\"/care-line/rss.xml\">Feed</a></div></article></div></section>"
        "</body></html>",
        encoding="utf-8",
    )
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text((pages_repo / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    (site_root / "gaza").mkdir(parents=True, exist_ok=True)
    (site_root / "gaza" / "archive.html").write_text("<html><body></body></html>", encoding="utf-8")
    (site_root / "gaza" / "rss.xml").write_text("<rss><channel></channel></rss>", encoding="utf-8")
    add_gaza_site_edition(site_root, "2026-08-15")
    (site_root / "gaza" / "editions" / "2026-08-15" / "index.html").write_text(
        "<html><body><article><h3>Small-scale projects offer hope for Gaza farmers rebuilding lives</h3></article></body></html>",
        encoding="utf-8",
    )
    (site_root / "gaza" / "archive.html").write_text(
        '<html><body><a href="editions/2026-08-15/">2026-08-15</a></body></html>',
        encoding="utf-8",
    )
    add_cascadia_site_edition(site_root, "2026-05-03")
    (site_root / "american-pressure").mkdir(parents=True, exist_ok=True)
    (site_root / "american-pressure" / "archive.html").write_text("<html><body></body></html>", encoding="utf-8")
    add_american_pressure_site_edition(site_root, "2026-08-08")
    (site_root / "food-line" / "editions" / "2026-08-05").mkdir(parents=True, exist_ok=True)
    (site_root / "food-line" / "editions" / "2026-08-05" / "index.html").write_text(
        "<html><body>Superior food pantry closes after more than 30 years</body></html>",
        encoding="utf-8",
    )
    (site_root / "food-line" / "archive.html").write_text(
        '<html><body><a href="editions/2026-08-05/">Superior food pantry closes after more than 30 years</a></body></html>',
        encoding="utf-8",
    )
    (site_root / "food-line" / "rss.xml").write_text(
        '<rss><channel><item><link>https://dispatches.thebluefernco.com/food-line/editions/2026-08-05/</link></item></channel></rss>',
        encoding="utf-8",
    )
    (site_root / "food-line" / "podcast.xml").write_text(
        '<rss><channel><item><link>https://dispatches.thebluefernco.com/food-line/audio/2026-08-05-transcript.html</link></item></channel></rss>',
        encoding="utf-8",
    )
    (site_root / "food-line" / "audio").mkdir(parents=True, exist_ok=True)
    (site_root / "food-line" / "map").mkdir(parents=True, exist_ok=True)
    (site_root / "care-line").mkdir(parents=True, exist_ok=True)
    (site_root / "care-line" / "index.html").write_text(
        "<html><body>Miles Hospital proposes closing its labor and delivery center</body></html>",
        encoding="utf-8",
    )
    (site_root / "care-line" / "archive.html").write_text(
        '<html><body><a href="editions/2026-08-05/">Miles Hospital proposes closing its labor and delivery center</a></body></html>',
        encoding="utf-8",
    )
    (site_root / "care-line" / "rss.xml").write_text(
        '<rss><channel><item><link>https://dispatches.thebluefernco.com/care-line/editions/2026-08-05/</link></item></channel></rss>',
        encoding="utf-8",
    )

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-15"}],
        },
    )
    monkeypatch.setattr(generator, "validate_pages_publish", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(generator, "validate_pages_repo_copy_scope", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_copy_parity", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_cascadia_pages_copy_consistency", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_repo_after_copy", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "ensure_pages_branch", lambda *args, **kwargs: {"current_branch": "gh-pages", "target_pages_branch": "gh-pages", "checked_out_branch": "gh-pages", "fetch_attempted": False, "fetched": False, "created_pages_branch": False, "warnings": [], "errors": []})
    monkeypatch.setattr(generator, "maybe_commit_pages_repo", lambda *args, **kwargs: {"would_commit": False, "committed": False, "commit_sha": None, "committed_branch": None, "message": "commit flag not set"})
    def fake_refresh_shared_release_surfaces_from_pages_inventory(pages_repo_path: Path, *, dry_run: bool, target_dispatch: str = "gaza"):
        homepage = pages_repo_path / "index.html"
        homepage.write_text(
            "<html><body><section class=\"section-block\"><div class=\"section-heading\"><p class=\"eyebrow\">The current edition desk</p><h2>Latest published developments</h2></div><div class=\"edition-grid\"><article class=\"edition-card edition-card--gaza\"><p class=\"topic-badge topic-badge--gaza\">GAZA</p><h3><a href=\"/gaza/editions/2026-08-15/\">New Gaza edition</a></h3><p class=\"edition-source\">Dispatches From Gaza &middot; August 15, 2026</p><p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article></div></section></body></html>",
            encoding="utf-8",
        )
        return {"ok": True, "refreshed": True, "target_dispatch": target_dispatch, "public_url": "/gaza/editions/2026-08-15/", "edition_date": "2026-08-15", "title": "New Gaza edition", "source_count": 1, "message": "shared homepage refreshed from Pages inventory"}
    monkeypatch.setattr(generator, "refresh_shared_release_surfaces_from_pages_inventory", fake_refresh_shared_release_surfaces_from_pages_inventory)
    monkeypatch.setattr(generator, "_gaza_homepage_recent_edition_guard", lambda *args, **kwargs: {"ok": True, "decision": "allowed", "reasons": [], "old_dates": [], "new_dates": ["2026-08-15"], "added_dates": ["2026-08-15"], "removed_dates": []})
    monkeypatch.setattr(generator, "_gaza_public_surface_history_diagnostics", lambda *args, **kwargs: [])

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
        shared_homepage_dispatch="gaza",
    )

    refreshed_home = (pages_repo / "index.html").read_text(encoding="utf-8")
    assert result["ok"] is True
    assert result["build"]["shared_homepage_refresh"]["ok"] is True
    assert "/gaza/editions/2026-08-15/" in refreshed_home


def test_pages_publish_blocks_when_shared_homepage_cannot_discover_new_gaza_release(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    backup_root = work / "backups"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html><body><section class=\"section-block\"><div class=\"section-heading\"><p class=\"eyebrow\">The current edition desk</p><h2>Latest published developments</h2></div><div class=\"edition-grid\"><article class=\"edition-card edition-card--gaza\"><p class=\"topic-badge topic-badge--gaza\">GAZA</p><h3><a href=\"/gaza/editions/2026-08-05/\">Stale Gaza headline</a></h3><p class=\"edition-source\">Dispatches From Gaza &middot; August 5, 2026</p><p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article></div></section></body></html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text((pages_repo / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    (site_root / "gaza").mkdir(parents=True, exist_ok=True)
    (site_root / "gaza" / "archive.html").write_text("<html><body></body></html>", encoding="utf-8")
    (site_root / "gaza" / "rss.xml").write_text("<rss><channel></channel></rss>", encoding="utf-8")
    (site_root / "american-pressure").mkdir(parents=True, exist_ok=True)
    (site_root / "american-pressure" / "archive.html").write_text("<html><body></body></html>", encoding="utf-8")
    (site_root / "gaza" / "editions" / "2026-08-15").mkdir(parents=True, exist_ok=True)
    (site_root / "gaza" / "editions" / "2026-08-15" / "index.html").write_text("<html><body>Gaza daily</body></html>", encoding="utf-8")
    (site_root / "gaza" / "editions" / "2026-08-15" / "edition_manifest.json").write_text(json.dumps({"dispatch_slug": "gaza", "edition_date": "2026-08-15", "source_count": 1, "story_count": 1}), encoding="utf-8")
    (site_root / "gaza" / "editions" / "2026-08-15" / "sources_manifest.json").write_text(json.dumps([{"source_id": "gaza-src-001", "url": "https://example.com/gaza"}]), encoding="utf-8")
    (site_root / "gaza" / "editions" / "2026-08-15" / "curation_manifest.json").write_text(json.dumps([{"story_id": "gaza-story-001", "source_ids": ["gaza-src-001"]}]), encoding="utf-8")
    (site_root / "gaza" / "archive.html").write_text("<html><body><a href=\"editions/2026-08-15/\">2026-08-15</a></body></html>", encoding="utf-8")
    (site_root / "gaza" / "rss.xml").write_text("<rss><channel><item><link>https://dispatches.thebluefernco.com/gaza/editions/2026-08-15/</link></item></channel></rss>", encoding="utf-8")

    monkeypatch.setattr(generator, "build_site", lambda *args, **kwargs: {"ok": True, "warnings": [], "errors": [], "backfilled_public_editions": [], "gaza_editions_discovered": [], "gaza_editions_backfilled": [], "gaza_editions_skipped": [], "gaza_archive_entries_written": [{"edition_date": "2026-08-15"}]})
    monkeypatch.setattr(generator, "validate_pages_publish", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(generator, "validate_pages_repo_copy_scope", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_copy_parity", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_cascadia_pages_copy_consistency", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_repo_after_copy", lambda *args, **kwargs: [])
    def fake_refresh_shared_release_surfaces_from_pages_inventory(pages_repo_path: Path, *, dry_run: bool, target_dispatch: str = "gaza"):
        return {
            "ok": False,
            "refreshed": False,
            "target_dispatch": target_dispatch,
            "message": "no eligible public release found for gaza in Pages inventory",
        }

    monkeypatch.setattr(generator, "refresh_shared_release_surfaces_from_pages_inventory", fake_refresh_shared_release_surfaces_from_pages_inventory)
    monkeypatch.setattr(generator, "maybe_commit_pages_repo", lambda *args, **kwargs: {"would_commit": False, "committed": False, "commit_sha": None, "committed_branch": None, "message": "commit flag not set"})
    monkeypatch.setattr(generator, "discover_public_releases", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "_gaza_homepage_recent_edition_guard", lambda *args, **kwargs: {"ok": True, "decision": "allowed", "reasons": [], "old_dates": [], "new_dates": ["2026-08-15"], "added_dates": ["2026-08-15"], "removed_dates": []})
    monkeypatch.setattr(generator, "_gaza_public_surface_history_diagnostics", lambda *args, **kwargs: [])

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
    )

    assert result["ok"] is False
    assert result["build"]["shared_homepage_refresh"]["ok"] is False
    assert result["build"]["shared_homepage_refresh"]["message"] == "no eligible public release found for gaza in Pages inventory"


def test_pages_publish_refreshes_shared_homepage_for_food_line_when_explicitly_enabled(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    backup_root = work / "backups"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text(
        "<html><body><section class=\"section-block\"><div class=\"section-heading\"><p class=\"eyebrow\">The current edition desk</p><h2>Latest published developments</h2></div><div class=\"edition-grid\"><article class=\"edition-card edition-card--food-line\"><p class=\"topic-badge topic-badge--food-line\">FOOD LINE</p><h3><a href=\"/food-line/editions/2026-08-14/\">Stale Food Line headline</a></h3><p class=\"edition-source\">Food Line Dispatch &middot; August 14, 2026</p><p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article></div></section></body></html>",
        encoding="utf-8",
    )
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text((pages_repo / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    (site_root / "food-line").mkdir(parents=True, exist_ok=True)
    (site_root / "food-line" / "index.html").write_text("<html><body>Food Line home</body></html>", encoding="utf-8")
    (site_root / "food-line" / "archive.html").write_text("<html><body>Food Line archive</body></html>", encoding="utf-8")
    (site_root / "food-line" / "rss.xml").write_text("<rss><channel></channel></rss>", encoding="utf-8")
    edition = site_root / "food-line" / "editions" / "2026-08-15"
    edition.mkdir(parents=True, exist_ok=True)
    (edition / "index.html").write_text("<html><body>New Food Line edition</body></html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps({"dispatch_slug": "food-line", "edition_date": "2026-08-15", "title": "New Food Line edition", "source_count": 1, "story_count": 1, "publication_status": "published", "pages_status": "synced"}),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(json.dumps([{"source_id": "food-src-001", "url": "https://example.com/food"}]), encoding="utf-8")
    (edition / "curation_manifest.json").write_text(json.dumps([{"story_id": "food-story-001", "source_ids": ["food-src-001"]}]), encoding="utf-8")
    (pages_repo / "food-line" / "archive.html").parent.mkdir(parents=True, exist_ok=True)
    (pages_repo / "food-line" / "archive.html").write_text("<html><body><a href=\"editions/2026-08-15/\">2026-08-15</a></body></html>", encoding="utf-8")
    (pages_repo / "food-line" / "editions" / "2026-08-15").mkdir(parents=True, exist_ok=True)
    (pages_repo / "food-line" / "editions" / "2026-08-15" / "index.html").write_text("<html><body>Old Food Line edition</body></html>", encoding="utf-8")
    (pages_repo / "food-line" / "editions" / "2026-08-15" / "edition_manifest.json").write_text(
        json.dumps({"dispatch_slug": "food-line", "edition_date": "2026-08-15", "title": "New Food Line edition", "source_count": 1, "story_count": 1, "publication_status": "published", "pages_status": "synced"}),
        encoding="utf-8",
    )
    (pages_repo / "food-line" / "editions" / "2026-08-15" / "sources_manifest.json").write_text(json.dumps([{"source_id": "food-src-001", "url": "https://example.com/food"}]), encoding="utf-8")
    (pages_repo / "food-line" / "editions" / "2026-08-15" / "curation_manifest.json").write_text(json.dumps([{"story_id": "food-story-001", "source_ids": ["food-src-001"]}]), encoding="utf-8")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {"ok": True, "warnings": [], "errors": [], "backfilled_public_editions": [], "gaza_editions_discovered": [], "gaza_editions_backfilled": [], "gaza_editions_skipped": [], "gaza_archive_entries_written": []},
    )
    monkeypatch.setattr(generator, "validate_pages_publish", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(generator, "validate_pages_repo_copy_scope", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_copy_parity", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_cascadia_pages_copy_consistency", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_repo_after_copy", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        generator,
        "refresh_shared_release_surfaces_from_pages_inventory",
        lambda pages_repo_path, *, dry_run, target_dispatch="gaza": {
            "ok": True,
            "refreshed": True,
            "target_dispatch": target_dispatch,
            "public_url": "/food-line/editions/2026-08-15/",
            "edition_date": "2026-08-15",
            "title": "New Food Line edition",
            "source_count": 1,
            "message": "shared homepage refreshed from Pages inventory",
        },
    )
    monkeypatch.setattr(generator, "maybe_commit_pages_repo", lambda *args, **kwargs: {"would_commit": False, "committed": False, "commit_sha": None, "committed_branch": None, "message": "commit flag not set"})

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
        shared_homepage_dispatch="food-line",
    )

    refreshed_home = (pages_repo / "index.html").read_text(encoding="utf-8")
    assert result["ok"] is True
    assert result["build"]["shared_homepage_refresh"]["ok"] is True
    assert result["build"]["shared_homepage_refresh"]["target_dispatch"] == "food-line"
    assert result["build"]["shared_homepage_refresh"]["public_url"] == "/food-line/editions/2026-08-15/"
    assert refreshed_home == (pages_repo / "index.html").read_text(encoding="utf-8")


def test_pages_publish_allows_gaza_homepage_shrink_with_explicit_override(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    (pages_repo / "index.html").write_text("<html>Root</html>", encoding="utf-8")
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
    add_gaza_public_history_surface(site_root, ["2026-07-04", "2026-07-03"], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(site_root, "2026-07-04")
    add_gaza_public_history_surface(pages_repo, [
        "2026-07-03",
        "2026-07-02",
        "2026-07-01",
        "2026-06-30",
        "2026-06-29",
        "2026-06-28",
        "2026-06-27",
        "2026-06-26",
        "2026-06-25",
        "2026-06-24",
    ], archive_dates=["2026-07-04"], audio_dates=["2026-07-04"])
    add_gaza_site_edition(pages_repo, "2026-07-04")

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-07-04"}],
        },
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=work / "backups",
        only_dispatches=("gaza",),
        allow_listing_shrink=True,
    )

    assert result["ok"] is True
    assert result["gaza_homepage_recent_edition_guard"]["decision"] == "allowed_by_override"


def test_pages_publish_copies_food_line_audio_map_and_feed_artifacts(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    food_root = site_root / "food-line"
    assets = food_root / "assets"
    edition = food_root / "editions" / "2026-06-01"
    audio = food_root / "audio"
    fmap = food_root / "map"
    assets.mkdir(parents=True, exist_ok=True)
    edition.mkdir(parents=True, exist_ok=True)
    audio.mkdir(parents=True, exist_ok=True)
    fmap.mkdir(parents=True, exist_ok=True)
    repo_assets = work / "assets"
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>2026-06-01</html>", encoding="utf-8")
    (food_root / "rss.xml").write_text("<rss/>", encoding="utf-8")
    (food_root / "podcast.xml").write_text("<rss/>", encoding="utf-8")
    (audio / "podcast.xml").write_text("<rss/>", encoding="utf-8")
    (assets / "food-line-logo.png").write_bytes((repo_assets / "food-line-logo.png").read_bytes())
    (assets / "site.css").write_text("body{}", encoding="utf-8")
    (assets / "bluefern.png").write_bytes((repo_assets / "bluefern.png").read_bytes())
    (edition / "index.html").write_text("<html>Food Line edition</html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps(
                {
                    "dispatch_slug": "food-line",
                    "edition_date": "2026-06-01",
                    "public_story_count": 1,
                    "public_rendered": True,
                    "edition_mode": "current_update",
                    "source_freshness_status": "passed",
                    "freshness_window_days": 14,
                    "stale_public_story_count": 0,
                    "excluded_stale_source_count": 0,
                    "stale_source_ids": [],
                    "qualified_primary_count": 1,
                    "skip_reason": "",
                },
                indent=2,
            ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": "food-src-1", "title": "Source", "url": "https://example.com"}], indent=2),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "food-story-1", "source_ids": ["food-src-1"]}], indent=2),
        encoding="utf-8",
    )
    (fmap / "index.html").write_text("<html>Food Line map</html>", encoding="utf-8")
    (fmap / "map_data.json").write_text(json.dumps({"edition_date": "2026-06-01", "markers": []}), encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    assert (pages_repo / "food-line" / "index.html").exists()
    assert (pages_repo / "food-line" / "editions" / "2026-06-01" / "index.html").exists()
    assert (pages_repo / "food-line" / "map" / "index.html").exists()
    assert (pages_repo / "food-line" / "audio" / "podcast.xml").exists()
    assert (pages_repo / "food-line" / "podcast.xml").exists()
    assert (pages_repo / "food-line" / "assets" / "food-line-logo.png").exists()
    assert (pages_repo / "food-line" / "assets" / "food-line-dispatch-social.jpg").exists()
    assert (pages_repo / "food-line" / "assets" / "food-line-dispatch-social.png").exists()


def test_pages_publish_removes_nested_duplicate_dispatch_trees(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    food_root = site_root / "food-line"
    food_root.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Food Line archive</html>", encoding="utf-8")

    for root in (food_root / "food-line", pages_repo / "food-line" / "food-line"):
        (root / "editions" / "2026-06-01").mkdir(parents=True, exist_ok=True)
        (root / "index.html").write_text("<html>Nested duplicate</html>", encoding="utf-8")
        (root / "archive.html").write_text("<html>Nested archive</html>", encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert not (food_root / "food-line").exists()
    assert not (pages_repo / "food-line" / "food-line").exists()
    assert result["nested_duplicate_dispatch_paths_removed"]
    assert any("food-line/food-line" in path.replace("\\", "/") for path in result["nested_duplicate_dispatch_paths_removed"])


def test_pages_publish_preserves_skipped_food_line_editions(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    food_root = site_root / "food-line"
    stale_edition = pages_repo / "food-line" / "editions" / "2026-06-01"
    stale_edition.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Archive</html>", encoding="utf-8")
    (food_root / "rss.xml").write_text("<rss/>", encoding="utf-8")
    (food_root / "podcast.xml").write_text("<rss/>", encoding="utf-8")
    (stale_edition / "index.html").write_text("<html>Stale skipped edition</html>", encoding="utf-8")
    (stale_edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "food-line",
                "edition_date": "2026-06-01",
                "public_rendered": False,
                "qualified_primary_count": 0,
                "skip_reason": "No new primary food-access signal qualified for public Food Line publication.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    before = {
        path.relative_to(pages_repo).as_posix(): path.read_bytes()
        for path in stale_edition.rglob("*")
        if path.is_file()
    }

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    after = {
        path.relative_to(pages_repo).as_posix(): path.read_bytes()
        for path in stale_edition.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_pages_publish_preserves_existing_food_line_history_when_source_site_is_scoped_to_new_backfill(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    food_root = site_root / "food-line"

    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Archive</html>", encoding="utf-8")
    (food_root / "rss.xml").write_text("<rss/>", encoding="utf-8")
    (food_root / "podcast.xml").write_text("<rss/>", encoding="utf-8")

    write_min_food_line_public_edition(
        pages_repo,
        "2026-06-25",
        body_html="<html><body>Pages 2026-06-25</body></html>",
    )
    write_min_food_line_public_edition(
        pages_repo,
        "2026-06-26",
        body_html="<html><body>Pages 2026-06-26</body></html>",
    )
    write_min_food_line_public_edition(
        site_root,
        "2026-06-27",
        body_html="<html><body>Site 2026-06-27</body></html>",
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    assert (pages_repo / "food-line" / "editions" / "2026-06-25" / "index.html").exists()
    assert (pages_repo / "food-line" / "editions" / "2026-06-26" / "index.html").exists()
    assert (pages_repo / "food-line" / "editions" / "2026-06-27" / "index.html").read_text(encoding="utf-8") == "<html><body>Site 2026-06-27</body></html>"
    preserved = {(item["dispatch"], item["edition_date"]) for item in result["public_pages_editions_preserved"]}
    assert ("food-line", "2026-06-25") in preserved
    assert ("food-line", "2026-06-26") in preserved


def test_pages_publish_preserves_prior_food_line_backfills_across_sequential_dates(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    food_root = site_root / "food-line"

    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Archive</html>", encoding="utf-8")
    (food_root / "rss.xml").write_text("<rss/>", encoding="utf-8")
    (food_root / "podcast.xml").write_text("<rss/>", encoding="utf-8")

    write_min_food_line_public_edition(
        pages_repo,
        "2026-06-25",
        body_html="<html><body>Pages 2026-06-25</body></html>",
    )
    write_min_food_line_public_edition(
        site_root,
        "2026-06-27",
        body_html="<html><body>Site 2026-06-27</body></html>",
    )

    first = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert first["ok"] is True
    assert (pages_repo / "food-line" / "editions" / "2026-06-25" / "index.html").exists()
    assert (pages_repo / "food-line" / "editions" / "2026-06-27" / "index.html").exists()

    shutil.rmtree(site_root / "food-line" / "editions" / "2026-06-27")
    write_min_food_line_public_edition(
        site_root,
        "2026-06-28",
        body_html="<html><body>Site 2026-06-28</body></html>",
    )

    second = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert second["ok"] is True
    for edition_date in ("2026-06-25", "2026-06-27", "2026-06-28"):
        assert (pages_repo / "food-line" / "editions" / edition_date / "index.html").exists()


def test_food_line_only_dispatch_publish_does_not_copy_other_dispatch_files(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    food_root = site_root / "food-line"
    edition = food_root / "editions" / "2026-06-01"
    edition.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>2026-06-01</html>", encoding="utf-8")
    (food_root / "rss.xml").write_text("<rss/>", encoding="utf-8")
    (edition / "index.html").write_text("<html>Food Line edition</html>", encoding="utf-8")
    (edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "food-line",
                "edition_date": "2026-06-01",
                "public_story_count": 1,
                "public_rendered": True,
                "qualified_primary_count": 1,
                "skip_reason": "",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (edition / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": "food-src-1", "title": "Source", "url": "https://example.com"}], indent=2),
        encoding="utf-8",
    )
    (edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "food-story-1", "source_ids": ["food-src-1"]}], indent=2),
        encoding="utf-8",
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-06-01",
        expect_dispatches=("food-line",),
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    copied = result["files_copied"]
    assert copied
    assert not any("\\gaza\\" in path.lower() or "/gaza/" in path.lower() for path in copied)
    assert not any("\\cascadia\\" in path.lower() or "/cascadia/" in path.lower() for path in copied)
    assert not any("\\american-pressure\\" in path.lower() or "/american-pressure/" in path.lower() for path in copied)


@pytest.mark.parametrize("nested_path", [
    "food-line/food-line/index.html",
    "gaza/gaza/index.html",
    "cascadia/cascadia/index.html",
])
def test_validate_pages_repo_copy_scope_rejects_nested_duplicate_dispatch_paths(tmp_path: Path, nested_path: str):
    pages_repo = tmp_path / "pages"
    pages_repo.mkdir()
    errors = validate_pages_repo_copy_scope(
        pages_repo,
        ("food-line",),
        changed_paths=[pages_repo / nested_path],
    )

    assert any("nested duplicate dispatch path" in error for error in errors)


def test_dry_run_reports_nested_duplicate_pages_paths_without_removing_them(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    food_root = work / "output" / "site" / "food-line"
    food_root.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Food Line archive</html>", encoding="utf-8")
    nested = pages_repo / "food-line" / "food-line"
    nested.mkdir(parents=True, exist_ok=True)
    (nested / "index.html").write_text("nested", encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    assert nested.exists()
    assert any("food-line/food-line" in path.replace("\\", "/") for path in result["nested_duplicate_dispatch_paths_that_would_be_removed"])


def test_pages_repo_validation_failure_leaves_nested_duplicate_pages_paths_intact(built_site, monkeypatch):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    food_root = work / "output" / "site" / "food-line"
    food_root.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Food Line archive</html>", encoding="utf-8")
    nested = pages_repo / "food-line" / "food-line"
    nested.mkdir(parents=True, exist_ok=True)
    (nested / "index.html").write_text("nested", encoding="utf-8")

    def fail_pages_branch(*args, **kwargs):
        return {
            "current_branch": "main",
            "target_pages_branch": "gh-pages",
            "checked_out_branch": None,
            "fetch_attempted": False,
            "fetched": False,
            "created_pages_branch": False,
            "warnings": [],
            "errors": ["pages_repo_not_synced_with_origin: local HEAD is behind origin/gh-pages."],
        }

    monkeypatch.setattr(generator, "ensure_pages_branch", fail_pages_branch)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is False
    assert any("pages_repo_not_synced_with_origin" in error for error in result["errors"])
    assert nested.exists()
    assert result["nested_duplicate_dispatch_paths_removed"] == []


def test_real_publish_removes_nested_duplicate_pages_paths_after_validation_passes(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    food_root = work / "output" / "site" / "food-line"
    food_root.mkdir(parents=True, exist_ok=True)
    (food_root / "index.html").write_text("<html>Food Line home</html>", encoding="utf-8")
    (food_root / "archive.html").write_text("<html>Food Line archive</html>", encoding="utf-8")
    nested = pages_repo / "food-line" / "food-line"
    nested.mkdir(parents=True, exist_ok=True)
    (nested / "index.html").write_text("nested", encoding="utf-8")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("food-line",),
    )

    assert result["ok"] is True
    assert not nested.exists()
    assert any("food-line/food-line" in path.replace("\\", "/") for path in result["nested_duplicate_dispatch_paths_removed"])


def test_attached_landing_index_contains_american_pressure_map_button():
    repo = Path(__file__).parent.parent
    attached = repo / "bluefern-dispatches-pages" / "assets" / "index_updated_logo.html"
    fallback = repo / "output" / "site_bluefern_root" / "index.html"
    path = attached if attached.exists() else fallback
    if not path.exists():
        pytest.skip("attached landing index fixture not present in this checkout")
    html = path.read_text(encoding="utf-8")
    assert "The American Pressure Map" in html
    assert "https://dispatches.thebluefernco.com/american-pressure/map/" in html


def test_bluehost_root_upload_index_contains_american_pressure_map_button():
    repo = Path(__file__).parent.parent
    path = repo / "output" / "site_bluefern_root" / "index.html"
    if not path.exists():
        pytest.skip("site_bluefern_root fixture not present in this checkout")
    html = path.read_text(encoding="utf-8")
    assert "The American Pressure Map" in html
    assert "https://dispatches.thebluefernco.com/american-pressure/map/" in html


def test_commit_flag_does_not_imply_push(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(work, pages_repo, None, dry_run=True, commit=True, no_push=True, backup_root=backup_root)

    assert result["would_commit"] is True
    assert result["committed"] is False
    assert result["would_push"] is False
    assert result["pushed"] is False
    assert result["no_push"] is True
    assert result["target_pages_branch"] == "gh-pages"
    assert "git push origin gh-pages" in result["manual_push_command"]


def test_pages_publish_commits_on_gh_pages_branch(built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    add_shared_dispatch_directory_template(pages_repo)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=True,
        no_push=True,
        backup_root=backup_root,
        pages_branch="gh-pages",
        visual_validation=False,
    )

    assert result["ok"] is True
    assert result["current_branch"] == "main"
    assert result["checked_out_branch"] == "gh-pages"
    assert result["committed_branch"] == "gh-pages"
    assert result["committed"] is True
    assert result["would_push"] is False
    assert result["pushed"] is False
    assert (pages_repo / ".git").exists()
    assert (pages_repo / "CNAME").read_text(encoding="utf-8").strip() == CNAME_VALUE


def test_gaza_public_lists_merge_pages_repo_history_when_local_site_is_sparser(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    local_edition = site_root / "gaza" / "editions" / "2026-07-04"
    local_edition.mkdir(parents=True, exist_ok=True)
    (local_edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "gaza",
                "edition_date": "2026-07-04",
                "source_count": 1,
                "story_count": 1,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (local_edition / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": "gaza-local-1"}], indent=2),
        encoding="utf-8",
    )
    (local_edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "gaza-local-story-1"}], indent=2),
        encoding="utf-8",
    )

    pages_edition = tmp_path / "bluefern-dispatches-pages" / "gaza" / "editions" / "2026-07-03"
    pages_edition.mkdir(parents=True, exist_ok=True)
    (pages_edition / "edition_manifest.json").write_text(
        json.dumps(
            {
                "dispatch_slug": "gaza",
                "edition_date": "2026-07-03",
                "source_count": 1,
                "story_count": 1,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (pages_edition / "sources_manifest.json").write_text(
        json.dumps([{"source_record_id": "gaza-pages-1"}], indent=2),
        encoding="utf-8",
    )
    (pages_edition / "curation_manifest.json").write_text(
        json.dumps([{"story_id": "gaza-pages-story-1"}], indent=2),
        encoding="utf-8",
    )

    dates = generator.discover_public_edition_dates(site_root, "gaza")
    dispatch = DispatchConfig(slug="gaza", name="Dispatches From Gaza", edition_date="2026-07-04", tagline="Daily briefing", logo="gaza-logo.png", sources=[], stories=[], detail_artifacts=[])
    index_html = generator.render_dispatch_index_for_dates(dispatch, dates, site_root)
    archive_html = generator.render_archive_for_dates(dispatch, dates, site_root)
    rss_xml = generator.render_rss_for_dates(dispatch, dates, site_root)

    assert dates == ["2026-07-04", "2026-07-03"]
    for body in (index_html, archive_html, rss_xml):
        assert "2026-07-04" in body
        assert "2026-07-03" in body


def test_gaza_public_lists_do_not_apply_later_runner_dedupe_to_pages_history(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    add_gaza_public_history_surface(
        pages_root,
        ["2026-08-29", "2026-08-28"],
        audio_dates=["2026-08-29", "2026-08-28"],
    )
    add_gaza_public_history_surface(site_root, [])
    for edition_date in ("2026-08-28", "2026-08-29"):
        add_gaza_site_edition(pages_root, edition_date)
    for edition_date in ("2026-09-01", "2026-09-02"):
        add_gaza_site_edition(site_root, edition_date)
    add_gaza_site_edition(site_root, "2026-08-29")

    later_dedupe = tmp_path / "data" / "dispatches" / "gaza" / "editions" / "2026-08-29" / "dedupe_report.json"
    later_dedupe.parent.mkdir(parents=True, exist_ok=True)
    later_dedupe.write_text(
        json.dumps(
            {
                "input_candidate_count": 12,
                "kept_candidate_count": 0,
                "suppressed_candidate_count": 1,
            }
        ),
        encoding="utf-8",
    )
    audio_files = [
        pages_root / "gaza" / "audio" / "index.html",
        pages_root / "gaza" / "audio" / "podcast.xml",
        pages_root / "gaza" / "podcast.xml",
    ]
    audio_before = {path: path.read_bytes() for path in audio_files}

    dates = generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-09-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    archive_html = generator.render_archive_for_dates(dispatch, dates, site_root)
    rss_xml = generator.render_rss_for_dates(dispatch, dates, site_root)

    assert dates == ["2026-09-02", "2026-09-01", "2026-08-29", "2026-08-28"]
    assert generator._gaza_public_edition_is_listable(site_root, "2026-08-28", pages_root) is True
    assert generator._gaza_public_edition_is_listable(site_root, "2026-08-29", pages_root) is True
    assert generator._gaza_public_edition_is_listable(site_root, "2026-09-01", pages_root) is True
    assert generator._gaza_public_edition_is_listable(site_root, "2026-09-02", pages_root) is True
    assert "2026-08-29" in archive_html
    assert "2026-08-29" in rss_xml
    assert {path: path.read_bytes() for path in audio_files} == audio_before


def test_generated_gaza_index_recent_editions_do_not_duplicate_date_links(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-01",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(
        dispatch,
        ["2026-10-01", "2026-09-30", "2026-09-29"],
        site_root,
    )
    recent_html = index_html.split('<ul class="edition-list gaza-readable-list">', 1)[1].split("</ul>", 1)[0]
    recent_text = re.sub(r"<[^>]+>", "", recent_html)
    compact_recent_text = re.sub(r"\s+", "", recent_text)

    assert "<h2>Recent Editions</h2>" not in index_html
    assert "<h2>Readable Briefings</h2>" in index_html
    assert "<h2>Recent Checks</h2>" in index_html
    assert '<article class="gaza-latest-card">' in index_html
    assert '<span class="edition-date">2026-10-01</span><a href="editions/2026-10-01/">2026-10-01</a>' not in index_html
    assert '<a class="briefing-row-title" href="editions/2026-10-01/">Daily briefing</a>' in index_html
    assert not re.search(r"(20\d{2}-\d{2}-\d{2})\1", compact_recent_text)


def test_gaza_landing_separates_readable_briefings_from_no_update_checks(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-30"])
    add_gaza_site_edition(site_root, "2026-09-30")
    add_gaza_no_update_status(site_root, "2026-10-02", source_count=3)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(dispatch, ["2026-09-30"], site_root)
    latest_html = re.search(r'<article class="gaza-latest-card">.*?</article>', index_html, re.DOTALL).group(0)
    readable_html = index_html.split('<ul class="edition-list gaza-readable-list">', 1)[1].split("</ul>", 1)[0]
    checks_html = index_html.split('<ul class="edition-list gaza-check-list">', 1)[1].split("</ul>", 1)[0]

    assert "<h2>Recent Editions</h2>" not in index_html
    assert '<article class="gaza-latest-card">' in latest_html
    assert '<p class="edition-date">2026-09-30</p>' in latest_html
    assert "<h3>Gaza daily</h3>" in latest_html
    assert "Daily briefing" in latest_html
    assert 'href="editions/2026-09-30/">Read briefing</a>' in latest_html
    assert "Read the latest readable update" not in latest_html
    assert "No qualifying update" not in latest_html
    assert 'href="editions/2026-09-30/">Gaza daily</a>' in readable_html
    assert "2026-10-02" not in readable_html
    assert '<li class="no-update-check"><span class="edition-date">2026-10-02</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">3 sources checked</span></li>' in checks_html
    assert 'href="editions/2026-10-02/"' not in index_html


def test_gaza_landing_latest_readable_update_can_use_catchup_after_newer_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, [])
    add_gaza_no_update_status(site_root, "2026-10-02", source_count=3)
    add_gaza_historical_catchup_publication(
        site_root,
        catchup_id="gaza-historical-catchup-2026-09-03",
        publication_date="2026-09-03",
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(dispatch, [], site_root)
    latest_html = re.search(r'<article class="gaza-latest-card">.*?</article>', index_html, re.DOTALL).group(0)

    assert '<article class="gaza-latest-card">' in latest_html
    assert '<p class="edition-date">2026-09-03</p>' in latest_html
    assert "<h3>Recovered Gaza development</h3>" in latest_html
    assert "Historical catch-up" in latest_html
    assert 'href="catchups/gaza-historical-catchup-2026-09-03/">Read catch-up</a>' in latest_html
    assert "Read the latest readable update" not in latest_html
    assert "No qualifying update" not in latest_html
    assert '<a class="briefing-row-title" href="catchups/gaza-historical-catchup-2026-09-03/">Recovered Gaza development</a>' in index_html
    assert '<li class="no-update-check"><span class="edition-date">2026-10-02</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">3 sources checked</span></li>' in index_html


def test_gaza_landing_keeps_older_catchups_beyond_recent_daily_limit(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    daily_dates = [
        "2026-10-03",
        "2026-10-01",
        "2026-09-30",
        "2026-09-29",
        "2026-09-27",
        "2026-09-26",
        "2026-09-24",
        "2026-09-23",
        "2026-09-22",
        "2026-09-18",
    ]
    add_gaza_public_history_surface(site_root, daily_dates)
    for date_text in daily_dates:
        add_gaza_site_edition(site_root, date_text)
    add_gaza_historical_catchup_publication(
        site_root,
        catchup_id="gaza-historical-catchup-aug29-sep02-2026-batch-01",
        publication_date="2026-09-02",
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-03",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(dispatch, daily_dates, site_root)
    readable_html = index_html.split('<ul class="edition-list gaza-readable-list">', 1)[1].split("</ul>", 1)[0]

    assert "gaza-historical-catchup-aug29-sep02-2026-batch-01" in readable_html
    assert '<a class="briefing-row-title" href="catchups/gaza-historical-catchup-aug29-sep02-2026-batch-01/">Recovered Gaza development</a>' in readable_html


def test_gaza_landing_limits_recent_checks_to_three_and_links_archive(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-30"])
    add_gaza_site_edition(site_root, "2026-09-30")
    for index, date in enumerate(["2026-10-02", "2026-09-28", "2026-09-25", "2026-09-21"], start=1):
        add_gaza_no_update_status(site_root, date, source_count=index)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(dispatch, ["2026-09-30"], site_root)
    checks_html = index_html.split('<ul class="edition-list gaza-check-list">', 1)[1].split("</ul>", 1)[0]

    assert checks_html.count('class="no-update-check"') == 3
    assert "2026-10-02" in checks_html
    assert "2026-09-28" in checks_html
    assert "2026-09-25" in checks_html
    assert "2026-09-21" not in checks_html
    assert '<a class="text-link" href="archive.html">Open the full archive</a>' in index_html


def test_gaza_archive_groups_entries_by_month_and_highlights_latest(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-10-01", "2026-09-30"])
    add_gaza_site_edition(site_root, "2026-10-01")
    add_gaza_site_edition(site_root, "2026-09-30")
    add_gaza_no_update_status(site_root, "2026-09-29", source_count=7)
    add_gaza_historical_catchup_publication(
        site_root,
        catchup_id="gaza-historical-catchup-2026-09-30",
        publication_date="2026-09-30",
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-01",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(
        dispatch,
        ["2026-10-01", "2026-09-30"],
        site_root,
    )

    assert '<section class="archive-latest"' in archive_html
    assert "<h2>October 2026</h2>" in archive_html
    assert "<h2>September 2026</h2>" in archive_html
    assert archive_html.index("<h2>October 2026</h2>") < archive_html.index("<h2>September 2026</h2>")
    assert '<a class="briefing-row-title" href="editions/2026-09-30/">Gaza daily</a>' in archive_html
    assert '<a class="briefing-row-title" href="catchups/gaza-historical-catchup-2026-09-30/">Recovered Gaza development</a>' in archive_html


def test_gaza_archive_compact_no_update_rows_are_not_edition_links(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-30"])
    add_gaza_site_edition(site_root, "2026-09-30")
    add_gaza_no_update_status(site_root, "2026-10-01", source_count=6)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-01",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(dispatch, ["2026-09-30"], site_root)

    assert 'data-record-type="monitoring" data-month="2026-10"' in archive_html
    assert '<span class="edition-date">2026-10-01</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">6 sources checked</span>' in archive_html
    assert 'href="editions/2026-10-01/"' not in archive_html
    assert "No new source-backed Gaza update met publication threshold today." not in archive_html


def test_gaza_latest_card_uses_real_title_when_metadata_exists(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-10-01"])
    add_gaza_site_edition(
        site_root,
        "2026-10-01",
        title="Gaza crossings update after new aid restrictions",
        summary="Aid agencies described reduced access at crossings.",
        source_count=4,
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-01",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    index_html = generator.render_dispatch_index_for_dates(dispatch, ["2026-10-01"], site_root)
    latest_html = re.search(r'<article class="gaza-latest-card">.*?</article>', index_html, re.DOTALL).group(0)
    readable_html = index_html.split('<ul class="edition-list gaza-readable-list">', 1)[1].split("</ul>", 1)[0]

    assert "<h3>Gaza crossings update after new aid restrictions</h3>" in latest_html
    assert "<h3>Daily briefing</h3>" not in latest_html
    assert "Aid agencies described reduced access at crossings." in latest_html
    assert "4 sources" in latest_html
    assert "Gaza crossings update after new aid restrictions" in readable_html
    assert '<a class="briefing-row-title" href="editions/2026-10-01/">2026-10-01</a>' not in readable_html


def test_gaza_archive_preserves_no_update_rows_and_renders_readable_metadata(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-10-01"])
    add_gaza_site_edition(
        site_root,
        "2026-10-01",
        title="Gaza hospital access update",
        summary="Hospitals reported access constraints in public source records.",
        source_count=3,
    )
    add_gaza_no_update_status(site_root, "2026-10-02", source_count=8)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(dispatch, ["2026-10-01"], site_root)

    assert "Gaza hospital access update" in archive_html
    assert "Hospitals reported access constraints in public source records." in archive_html
    assert "3 sources" in archive_html
    assert "Daily briefing" in archive_html
    assert 'data-record-type="monitoring" data-month="2026-10"' in archive_html
    assert '<span class="edition-date">2026-10-02</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">8 sources checked</span>' in archive_html
    assert 'href="editions/2026-10-02/"' not in archive_html


def test_food_archive_rows_render_title_source_count_and_secondary_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_food_line_site_edition(
        site_root,
        "2026-10-04",
        title="Kansas SNAP access reporting from JC Post and Kansas Reflector",
        summary="The item documented source-visible SNAP access pressure in Kansas.",
        source_count=2,
    )
    add_food_line_site_edition(
        site_root,
        "2026-10-03",
        title="Food Line no-current-update review",
        summary="No qualifying current public item met the line.",
        source_count=5,
        story_count=0,
        edition_mode="no_current_update",
        qualified_primary_count=0,
    )
    dispatch = DispatchConfig(
        slug="food-line",
        name="Food Line Dispatch",
        edition_date="2026-10-04",
        tagline="Food access pressure briefing",
        logo="food-line-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(dispatch, ["2026-10-04", "2026-10-03"], site_root)

    assert "Kansas SNAP access reporting from JC Post and Kansas Reflector" in archive_html
    assert "The item documented source-visible SNAP access pressure in Kansas." in archive_html
    assert "2 sources" in archive_html
    assert '<li class="archive-row archive-row--no-update"><span class="edition-date">2026-10-03</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">5 sources checked</span></li>' in archive_html
    assert 'href="editions/2026-10-03/"' not in archive_html


def test_shared_briefing_metadata_extraction_falls_back_for_sparse_older_editions(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-20"])
    add_gaza_site_edition(site_root, "2026-09-20")
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-09-20",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    row = generator.briefing_presentation_for_edition(site_root, dispatch, "2026-09-20")
    html = generator.render_archive_for_dates(dispatch, ["2026-09-20"], site_root)

    assert row.title in {"Gaza daily", "2026-09-20"}
    assert "2026-09-20" in html
    assert 'href="editions/2026-09-20/"' in html


def test_gaza_archive_latest_entry_skips_newer_no_update_rows(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-30"])
    add_gaza_site_edition(site_root, "2026-09-30")
    add_gaza_no_update_status(site_root, "2026-10-02", source_count=3)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(dispatch, ["2026-09-30"], site_root)
    latest_html = archive_html.split('<section class="archive-latest"', 1)[1].split("</section>", 1)[0]

    assert '<p class="archive-latest-date">2026-09-30</p>' in latest_html
    assert '<a class="button" href="editions/2026-09-30/">Read latest</a>' in latest_html
    assert "No qualifying update" not in latest_html
    assert 'data-record-type="monitoring" data-month="2026-10"' in archive_html
    assert '<span class="edition-date">2026-10-02</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">3 sources checked</span>' in archive_html


def test_gaza_archive_latest_entry_can_use_catchup_after_newer_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, [])
    add_gaza_no_update_status(site_root, "2026-10-02", source_count=3)
    add_gaza_historical_catchup_publication(
        site_root,
        catchup_id="gaza-historical-catchup-2026-09-30",
        publication_date="2026-09-30",
    )
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-02",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(dispatch, [], site_root)
    latest_html = archive_html.split('<section class="archive-latest"', 1)[1].split("</section>", 1)[0]

    assert '<p class="archive-latest-date">2026-09-30</p>' in latest_html
    assert "<h2>Recovered Gaza development</h2>" in latest_html
    assert '<a class="button" href="catchups/gaza-historical-catchup-2026-09-30/">Read catch-up</a>' in latest_html
    assert 'data-record-type="monitoring" data-month="2026-10"' in archive_html
    assert '<span class="edition-date">2026-10-02</span><span class="no-update-label">No qualifying update</span><span class="archive-row-note">3 sources checked</span>' in archive_html


def test_gaza_archive_edition_links_have_local_targets(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-10-01", "2026-09-30"])
    add_gaza_site_edition(site_root, "2026-10-01")
    add_gaza_site_edition(site_root, "2026-09-30")
    add_gaza_no_update_status(site_root, "2026-09-29", source_count=3)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-10-01",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )

    archive_html = generator.render_archive_for_dates(
        dispatch,
        ["2026-10-01", "2026-09-30"],
        site_root,
    )
    linked_dates = re.findall(r'href="editions/(\d{4}-\d{2}-\d{2})/"', archive_html)

    assert set(linked_dates) == {"2026-10-01", "2026-09-30"}
    for linked_date in linked_dates:
        assert (site_root / "gaza" / "editions" / linked_date / "index.html").exists()
    assert "2026-09-29" in archive_html
    assert "2026-09-29" not in linked_dates


def test_gaza_pages_history_still_rejects_malformed_edition(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    edition = pages_root / "gaza" / "editions" / "2026-08-29"
    edition.mkdir(parents=True)
    (edition / "edition_manifest.json").write_text("{not-json", encoding="utf-8")
    (edition / "sources_manifest.json").write_text(json.dumps([{"source_id": "source-1"}]), encoding="utf-8")
    (edition / "curation_manifest.json").write_text(json.dumps([{"story_id": "story-1"}]), encoding="utf-8")

    assert generator._gaza_public_edition_is_listable(site_root, "2026-08-29", pages_root) is False
    assert generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root) == []


def test_gaza_local_edition_with_failed_dedupe_remains_unlistable(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, [])
    add_gaza_site_edition(site_root, "2026-09-02")
    dedupe_path = tmp_path / "data" / "dispatches" / "gaza" / "editions" / "2026-09-02" / "dedupe_report.json"
    dedupe_path.parent.mkdir(parents=True, exist_ok=True)
    dedupe_path.write_text(
        json.dumps({"input_candidate_count": 8, "kept_candidate_count": 0}),
        encoding="utf-8",
    )

    assert generator._gaza_public_edition_is_listable(site_root, "2026-09-02") is False
    assert generator.discover_public_edition_dates(site_root, "gaza") == []


def test_gaza_no_update_beats_stale_local_same_day_edition_residue(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    add_gaza_public_history_surface(site_root, ["2026-09-24"])
    add_gaza_site_edition(site_root, "2026-09-24")
    add_gaza_site_edition(site_root, "2026-09-25")
    add_gaza_no_update_status(site_root, "2026-09-25", source_count=5)

    dates = generator.discover_public_edition_dates(site_root, "gaza")
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-09-25",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    index_html = generator.render_dispatch_index_for_dates(dispatch, dates, site_root)
    archive_html = generator.render_archive_for_dates(dispatch, dates, site_root)
    rss_xml = generator.render_rss_for_dates(dispatch, dates, site_root)

    assert dates == ["2026-09-24"]
    assert 'href="editions/2026-09-24/">Read briefing</a>' in index_html
    assert "2026-09-25" in index_html
    assert "No qualifying update" in index_html
    assert "5 sources checked" in index_html
    assert 'href="editions/2026-09-25/"' not in index_html
    assert 'href="editions/2026-09-25/"' not in archive_html
    assert "editions/2026-09-25/" not in rss_xml


def test_gaza_untracked_pages_residue_cannot_supersede_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    add_gaza_public_history_surface(site_root, ["2026-09-24"])
    add_gaza_site_edition(site_root, "2026-09-24")
    add_gaza_no_update_status(site_root, "2026-09-25", source_count=5)
    init_real_git_repo(pages_root)
    add_gaza_public_history_surface(pages_root, [])
    add_gaza_site_edition(pages_root, "2026-09-25")

    assert generator._gaza_public_edition_is_listable(site_root, "2026-09-25", pages_root) is False
    assert generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root) == ["2026-09-24"]


def test_gaza_committed_pages_edition_may_supersede_same_day_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    add_gaza_public_history_surface(site_root, ["2026-09-24"])
    add_gaza_site_edition(site_root, "2026-09-24")
    add_gaza_no_update_status(site_root, "2026-09-25", source_count=5)
    init_real_git_repo(pages_root)
    add_gaza_public_history_surface(pages_root, ["2026-09-25"])
    add_gaza_site_edition(pages_root, "2026-09-25")
    subprocess.run(["git", "add", "gaza"], cwd=pages_root, check=True)
    subprocess.run(["git", "commit", "-m", "publish gaza 2026-09-25"], cwd=pages_root, check=True, capture_output=True, text=True)
    mark_pages_origin_gh_pages(pages_root)

    dates = generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root)
    dispatch = DispatchConfig(
        slug="gaza",
        name="Dispatches From Gaza",
        edition_date="2026-09-25",
        tagline="Daily briefing",
        logo="gaza-logo.png",
        sources=[],
        stories=[],
        detail_artifacts=[],
    )
    index_html = generator.render_dispatch_index_for_dates(dispatch, dates, site_root)

    assert dates == ["2026-09-25", "2026-09-24"]
    assert 'href="editions/2026-09-25/">Read briefing</a>' in index_html
    assert "No qualifying update" not in index_html


def test_gaza_unpushed_pages_commit_cannot_supersede_same_day_no_update(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    pages_root = tmp_path / "bluefern-dispatches-pages"
    add_gaza_public_history_surface(site_root, ["2026-09-24"])
    add_gaza_site_edition(site_root, "2026-09-24")
    add_gaza_no_update_status(site_root, "2026-09-25", source_count=5)
    init_real_git_repo(pages_root)
    add_gaza_public_history_surface(pages_root, [])
    add_gaza_no_update_status(pages_root, "2026-09-25", source_count=5)
    subprocess.run(["git", "add", "gaza"], cwd=pages_root, check=True)
    subprocess.run(["git", "commit", "-m", "publish no-update"], cwd=pages_root, check=True, capture_output=True, text=True)
    mark_pages_origin_gh_pages(pages_root)
    add_gaza_public_history_surface(pages_root, ["2026-09-25"])
    add_gaza_site_edition(pages_root, "2026-09-25")
    (pages_root / "gaza/status/no-updates/2026-09-25.json").unlink()
    subprocess.run(["git", "add", "-A"], cwd=pages_root, check=True)
    subprocess.run(["git", "commit", "-m", "local unpushed normal edition"], cwd=pages_root, check=True, capture_output=True, text=True)

    dates = generator.discover_public_edition_dates(site_root, "gaza", pages_repo=pages_root)

    assert dates == ["2026-09-24"]


def test_gaza_public_link_consistency_blocks_dead_no_update_edition_link(tmp_path: Path):
    site_root = tmp_path / "output" / "site"
    gaza_root = site_root / "gaza"
    gaza_root.mkdir(parents=True)
    (site_root / "index.html").write_text("<html>site</html>", encoding="utf-8")
    (gaza_root / "index.html").write_text('<a href="editions/2026-09-25/">Read the latest briefing</a>', encoding="utf-8")
    (gaza_root / "archive.html").write_text('<a href="editions/2026-09-25/">2026-09-25</a>', encoding="utf-8")
    (gaza_root / "rss.xml").write_text("<rss><channel><item><link>https://dispatches.thebluefernco.com/gaza/editions/2026-09-25/</link></item></channel></rss>", encoding="utf-8")
    add_gaza_no_update_status(site_root, "2026-09-25", source_count=5)
    pages_root = tmp_path / "bluefern-dispatches-pages"
    init_real_git_repo(pages_root)

    errors, _warnings = validate_pages_publish(
        tmp_path,
        site_root,
        pages_root,
        require_git=True,
        only_dispatches=("gaza",),
        artifact_family="no-update",
        expect_date="2026-09-25",
    )

    assert any("gaza public dead edition link blocked" in error for error in errors)
    assert any("gaza no-update date rendered as clickable edition" in error for error in errors)


def test_only_dispatch_cascadia_bypasses_gaza_fallback_failure(monkeypatch, request, tmp_path_factory):
    work = registered_site_work_root(request, tmp_path_factory, "dispatches-cascadia")
    add_cascadia_dispatch_edition(work, "2026-05-10")
    monkeypatch.setenv("BLUEFERN_SEED_EDITION_DATE", "2026-05-10")

    def fail_all_gaza_candidates(*args, **kwargs):
        return [], {"input_candidate_count": 1, "suppressed_candidate_count": 1}

    monkeypatch.setattr("bluefern_dispatches.generator.filter_recent_duplicate_sources", fail_all_gaza_candidates)

    full = build_site(work, dry_run=False, backup_root=work / "backup")
    cascadia_only = build_site(work, dry_run=False, backup_root=work / "backup", only_dispatches=("cascadia",))

    assert full["ok"] is False
    assert any("No new source-backed Gaza developments after cross-edition dedupe" in error for error in full["errors"])
    assert cascadia_only["ok"] is True
    assert (work / "output" / "site" / "cascadia" / "editions" / "2026-05-10" / "index.html").exists()
    root_index = (work / "output" / "site" / "index.html").read_text(encoding="utf-8")
    assert "Dispatches From Gaza" in root_index
    assert "Food Line Dispatch" in root_index
    assert "The American Pressure Dispatch" in root_index


@pytest.mark.parametrize(
    ("dispatch_slug", "stale_html"),
    [
        (
            "gaza",
            "<html><body>stale gaza homepage</body></html>",
        ),
    ],
)
def test_scoped_build_preserves_modern_root_homepage(dispatch_slug, stale_html, built_site):
    work, _, _ = built_site
    repo = Path(__file__).parent.parent
    seed_date = {"gaza": "2026-08-07"}[dispatch_slug]
    import os
    previous_seed = os.environ.get("BLUEFERN_SEED_EDITION_DATE")
    os.environ["BLUEFERN_SEED_EDITION_DATE"] = seed_date
    site_root = work / "output" / "site"
    root_index = site_root / "index.html"
    original_root = '<!doctype html>\n<html><body><main>Latest published developments</main></body></html>\n'
    root_index.write_text(original_root, encoding="utf-8")
    scoped_index = site_root / dispatch_slug / "index.html"
    scoped_index.parent.mkdir(parents=True, exist_ok=True)
    scoped_index.write_text(stale_html, encoding="utf-8")
    add_gaza_site_edition(site_root, seed_date)

    try:
        result = build_site(work, dry_run=False, backup_root=work / "backup", only_dispatches=(dispatch_slug,))
    finally:
        if previous_seed is None:
            os.environ.pop("BLUEFERN_SEED_EDITION_DATE", None)
        else:
            os.environ["BLUEFERN_SEED_EDITION_DATE"] = previous_seed

    assert root_index.read_text(encoding="utf-8") == original_root
    assert scoped_index.read_text(encoding="utf-8") != stale_html
    assert seed_date in scoped_index.read_text(encoding="utf-8")
    assert (work / "output" / "dispatches" / "gaza" / "editions" / seed_date / "index.html").exists()
    assert "Latest published developments" in root_index.read_text(encoding="utf-8")


def test_pages_publish_refreshes_shared_homepage_before_commit(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    copy_repo_assets(Path(__file__).parent.parent, work)
    backup_root = work / "backups"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    (pages_repo / "CNAME").write_text("dispatches.thebluefernco.com\n", encoding="utf-8")
    stale_home = (
        "<!doctype html><html><body><section class=\"section-block\"><div class=\"section-heading\">"
        "<p class=\"eyebrow\">The current edition desk</p><h2>Latest published developments</h2></div>"
        "<div class=\"edition-grid\"><article class=\"edition-card edition-card--gaza\"><p class=\"topic-badge topic-badge--gaza\">GAZA</p>"
        "<h3><a href=\"/gaza/editions/2026-08-05/\">Stale Gaza headline</a></h3><p class=\"edition-source\">Dispatches From Gaza &middot; August 5, 2026</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article>"
        "<article class=\"edition-card edition-card--food-line\"><p class=\"topic-badge topic-badge--food-line\">FOOD LINE</p>"
        "<h3><a href=\"/food-line/editions/2026-08-05/\">Superior food pantry closes after more than 30 years</a></h3><p class=\"edition-source\">Food Line Dispatch &middot; August 5, 2026</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article>"
        "<article class=\"edition-card edition-card--care-line\"><p class=\"topic-badge topic-badge--care-line\">CARE LINE</p>"
        "<h3><a href=\"/care-line/editions/2026-08-05/\">Miles Hospital proposes closing its labor and delivery center</a></h3><p class=\"edition-source\">Care Line &middot; August 5, 2026</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><p class=\"edition-meta\">1 public source</p></article></div></section>"
        "<section class=\"section-block\"><div class=\"section-heading\"><p class=\"eyebrow\">Reporting now</p><h2>Active dispatches</h2>"
        "<p>Three active public products are publishing source-backed briefings for public reading.</p></div><div class=\"active-grid\">"
        "<article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p><p class=\"latest-label\">Latest public development</p>"
        "<h3 class=\"latest-headline\"><a href=\"/gaza/editions/2026-08-05/\">Stale Gaza headline</a></h3><p class=\"date-line\">Dispatches From Gaza &middot; August 5, 2026 &middot; 6:00 AM PT</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><h2>Dispatches From Gaza</h2><p class=\"card-description\">Daily source-backed reporting from Gaza.</p>"
        "<p class=\"cadence\">Daily</p><div class=\"card-actions\"><a class=\"button\" href=\"/gaza/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/gaza/archive.html\">Archive</a><a class=\"support-link\" href=\"/gaza/audio/index.html\">Audio</a>"
        "<a class=\"support-link\" href=\"/gaza/rss.xml\">Feed</a><a class=\"support-link\" href=\"/gaza/podcast.xml\">Podcast</a></div></article>"
        "<article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p><p class=\"latest-label\">Latest public development</p>"
        "<h3 class=\"latest-headline\"><a href=\"/food-line/editions/2026-08-05/\">Superior food pantry closes after more than 30 years</a></h3><p class=\"date-line\">Food Line Dispatch &middot; August 5, 2026</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><h2>Food Line Dispatch</h2><p class=\"card-description\">Source-backed reporting on food-access pressure and household strain.</p>"
        "<p class=\"cadence\">Daily</p><div class=\"card-actions\"><a class=\"button\" href=\"/food-line/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/food-line/archive.html\">Archive</a><a class=\"support-link\" href=\"/food-line/audio/index.html\">Audio</a>"
        "<a class=\"support-link\" href=\"/food-line/podcast.xml\">Podcast</a><a class=\"support-link\" href=\"/food-line/map/index.html\">Map</a></div></article>"
        "<article class=\"dispatch-card dispatch-card--featured\"><p class=\"status\">Active</p><p class=\"latest-label\">Latest public development</p>"
        "<h3 class=\"latest-headline\"><a href=\"/care-line/editions/2026-08-05/\">Miles Hospital proposes closing its labor and delivery center</a></h3><p class=\"date-line\">Care Line &middot; August 5, 2026</p>"
        "<p class=\"edition-provenance\">Based on public source reporting</p><h2>The Care Line Dispatch</h2><p class=\"card-description\">Source-backed reporting on healthcare-access pressure and service strain.</p>"
        "<p class=\"cadence\">Current public updates</p><div class=\"card-actions\"><a class=\"button\" href=\"/care-line/editions/2026-08-05/\">Read latest</a>"
        "<a class=\"text-link\" href=\"/care-line/archive.html\">Archive</a><a class=\"support-link\" href=\"/care-line/rss.xml\">Feed</a></div></article></div></section></body></html>"
    )
    (pages_repo / "index.html").write_text(stale_home, encoding="utf-8")
    (pages_repo / "dispatches").mkdir(parents=True, exist_ok=True)
    (pages_repo / "dispatches" / "index.html").write_text(stale_home, encoding="utf-8")
    for slug, title in (
        ("food-line", "Superior food pantry closes after more than 30 years"),
        ("care-line", "Miles Hospital proposes closing its labor and delivery center"),
    ):
        edition = pages_repo / slug / "editions" / "2026-08-05"
        edition.mkdir(parents=True, exist_ok=True)
        (edition / "index.html").write_text(f"<html><body><article><h3>{title}</h3></article></body></html>", encoding="utf-8")
        (edition / "edition_manifest.json").write_text(
            json.dumps(
                {
                    "dispatch_slug": slug,
                    "edition_date": "2026-08-05",
                    "public_archive_title": title,
                    "source_count": 1,
                    "public_release_status": "published",
                    "pages_release_status": "synced",
                }
            ),
            encoding="utf-8",
        )
        (edition / "sources_manifest.json").write_text(json.dumps([{"title": title}]), encoding="utf-8")
        (pages_repo / slug / "archive.html").write_text(
            f'<html><body><a href="editions/2026-08-05/">{title}</a></body></html>',
            encoding="utf-8",
        )
    site_root = work / "output" / "site"
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "index.html").write_text(stale_home, encoding="utf-8")
    add_gaza_public_history_surface(site_root, ["2026-08-15"], archive_dates=["2026-08-15"], audio_dates=["2026-08-15"])
    add_gaza_site_edition(site_root, "2026-08-15")
    site_root_gaza_manifest = json.loads((site_root / "gaza" / "editions" / "2026-08-15" / "edition_manifest.json").read_text(encoding="utf-8"))
    site_root_gaza_manifest["public_archive_title"] = "New Gaza edition"
    (site_root / "gaza" / "editions" / "2026-08-15" / "edition_manifest.json").write_text(
        json.dumps(site_root_gaza_manifest, indent=2),
        encoding="utf-8",
    )
    add_gaza_public_history_surface(pages_repo, ["2026-08-05"], archive_dates=["2026-08-05"], audio_dates=["2026-08-05"])
    add_gaza_site_edition(pages_repo, "2026-08-05")
    add_gaza_public_history_surface(pages_repo, ["2026-08-15"], archive_dates=["2026-08-15"], audio_dates=["2026-08-15"])
    add_gaza_site_edition(pages_repo, "2026-08-15")
    pages_repo_gaza_manifest = json.loads((pages_repo / "gaza" / "editions" / "2026-08-15" / "edition_manifest.json").read_text(encoding="utf-8"))
    pages_repo_gaza_manifest["public_archive_title"] = "New Gaza edition"
    (pages_repo / "gaza" / "editions" / "2026-08-15" / "edition_manifest.json").write_text(
        json.dumps(pages_repo_gaza_manifest, indent=2),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        generator,
        "build_site",
        lambda *args, **kwargs: {
            "ok": True,
            "warnings": [],
            "errors": [],
            "backfilled_public_editions": [],
            "gaza_editions_discovered": [],
            "gaza_editions_backfilled": [],
            "gaza_editions_skipped": [],
            "gaza_archive_entries_written": [{"edition_date": "2026-08-15"}],
        },
    )
    monkeypatch.setattr(generator, "validate_pages_publish", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(generator, "validate_pages_repo_copy_scope", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_copy_parity", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_cascadia_pages_copy_consistency", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "validate_pages_repo_after_copy", lambda *args, **kwargs: [])
    monkeypatch.setattr(generator, "maybe_commit_pages_repo", lambda *args, **kwargs: {"would_commit": False, "committed": False, "commit_sha": None, "committed_branch": None, "message": "commit flag not set"})
    monkeypatch.setattr(generator, "_gaza_homepage_recent_edition_guard", lambda *args, **kwargs: {"ok": True, "decision": "allowed", "reasons": [], "old_dates": [], "new_dates": ["2026-08-15"], "added_dates": ["2026-08-15"], "removed_dates": []})
    monkeypatch.setattr(generator, "_gaza_public_surface_history_diagnostics", lambda *args, **kwargs: [])

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("gaza",),
    )

    refreshed_home = (pages_repo / "index.html").read_text(encoding="utf-8")
    assert result["ok"] is True
    assert result["build"]["shared_homepage_refresh"]["ok"] is True
    refreshed_directory = (pages_repo / "dispatches" / "index.html").read_text(encoding="utf-8")
    assert "/gaza/editions/2026-08-15/" in refreshed_home
    assert "/gaza/editions/2026-08-15/" in refreshed_directory
    assert "Stale Gaza headline" not in refreshed_home
    assert "Stale Gaza headline" not in refreshed_directory
    assert "2026-08-05" in refreshed_home
    assert "2026-08-15" in refreshed_home
    assert "Older public release; monitoring continues between editions." in refreshed_home
    assert "Older public release; monitoring continues between editions." in refreshed_directory


def test_care_line_scoped_publish_does_not_scan_gaza_history(monkeypatch, built_site):
    work, backup_root, _ = built_site
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    site_root = work / "output" / "site"
    (pages_repo / "index.html").write_text(
        "<!doctype html><html><body><main>Latest published developments</main></body></html>",
        encoding="utf-8",
    )
    (site_root / "index.html").write_text(
        "<!doctype html><html><body><main>Latest published developments</main></body></html>",
        encoding="utf-8",
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("reconcile_gaza_public_editions should not run for care-line-only publishes")

    monkeypatch.setattr(generator, "reconcile_gaza_public_editions", fail_if_called)

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=True,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("care-line",),
        only_dispatches=("care-line",),
        allow_listing_shrink=False,
    )

    assert result["ok"] is True
    assert result["build"]["gaza_editions_discovered"] == []
    assert result["build"]["gaza_editions_backfilled"] == []
    assert result["build"]["gaza_archive_entries_written"] == []
    copied = [path.replace("\\", "/") for path in result["files_that_would_be_copied"]]
    assert not any("/gaza/" in path for path in copied)
    assert not any("/food-line/" in path for path in copied)


def test_targeted_ap_publish_refreshes_map_date_label_and_payload(built_site):
    work, backup_root, _ = built_site
    site_root = work / "output" / "site"
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    repo = Path(__file__).parent.parent
    src_dispatch_edition = repo / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    dst_dispatch_edition = work / "output" / "dispatches" / "american-pressure" / "editions" / "2026-05-23"
    if src_dispatch_edition.exists():
        shutil.copytree(src_dispatch_edition, dst_dispatch_edition, dirs_exist_ok=True)
    map_dir = site_root / "american-pressure" / "map"
    map_dir.mkdir(parents=True, exist_ok=True)
    (map_dir / "index.html").write_text(
        '<p class="ap-map-subtitle">Source-backed signs of household or community strain across the U.S. (May 10–May 16, 2026).</p>',
        encoding="utf-8",
    )
    (map_dir / "map_data.json").write_text(
        json.dumps({"edition_date": "2026-05-16", "display_date_range": "May 10–May 16, 2026"}, indent=2),
        encoding="utf-8",
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date="2026-05-23",
        expect_dispatches=("american-pressure",),
        only_dispatches=("american-pressure",),
    )

    assert result["ok"] is True
    pages_map_html = read(pages_repo / "american-pressure" / "map" / "index.html")
    pages_map_payload = json.loads(read(pages_repo / "american-pressure" / "map" / "map_data.json"))
    assert "May 17–May 23, 2026" in pages_map_html
    assert "/american-pressure/dashboard/" not in pages_map_html
    assert pages_map_payload.get("edition_date") == "2026-05-23"


def test_cascadia_only_publish_copies_map_files(built_site):
    work, backup_root, _ = built_site
    edition_dir = work / "output" / "dispatches" / "cascadia" / "editions" / "2026-05-03"
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "map.html").write_text("<html><body>map</body></html>", encoding="utf-8")
    (edition_dir / "map_data.json").write_text(json.dumps({"markers": []}, indent=2), encoding="utf-8")
    (edition_dir / "source_table.html").write_text("<html><body>source table</body></html>", encoding="utf-8")
    site_map_dir = work / "output" / "site" / "cascadia" / "map"
    site_map_dir.mkdir(parents=True, exist_ok=True)
    (site_map_dir / "source_table.html").write_text("<html><body>latest source table</body></html>", encoding="utf-8")
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        only_dispatches=("cascadia",),
    )

    assert result["ok"] is True
    assert (pages_repo / "cascadia" / "editions" / "2026-05-03" / "map.html").exists()
    assert (pages_repo / "cascadia" / "editions" / "2026-05-03" / "map_data.json").exists()
    assert (pages_repo / "cascadia" / "editions" / "2026-05-03" / "source_table.html").exists()
    assert (pages_repo / "cascadia" / "map" / "source_table.html").exists()
    assert result["only_dispatches"] == ["cascadia"]


def test_cascadia_publish_overwrites_stale_map_and_source_table_artifacts(built_site):
    work, backup_root, _ = built_site
    edition_date = "2026-05-03"
    site_root = work / "output" / "site"
    map_dir = site_root / "cascadia" / "map"
    map_dir.mkdir(parents=True, exist_ok=True)
    (map_dir / "index.html").write_text("<html><body>Report count: 5</body></html>", encoding="utf-8")
    (map_dir / "source_table.html").write_text(
        "<html><body><table><tr><th>Pressure Area</th></tr><tr><td>Environment and climate</td></tr></table></body></html>",
        encoding="utf-8",
    )
    pages_repo = make_pages_repo(work / "bluefern-dispatches-pages")
    stale_pages_map = pages_repo / "cascadia" / "map"
    stale_pages_map.mkdir(parents=True, exist_ok=True)
    (stale_pages_map / "index.html").write_text("<html><body>Report count: 11</body></html>", encoding="utf-8")
    (stale_pages_map / "source_table.html").write_text(
        "<html><body>Open latest Cascadia map WA government ID government</body></html>",
        encoding="utf-8",
    )

    result = publish_pages(
        work,
        pages_repo,
        None,
        dry_run=False,
        commit=False,
        no_push=True,
        backup_root=backup_root,
        expect_date=edition_date,
        only_dispatches=("cascadia",),
    )

    assert result["ok"] is True
    paths = [
        site_root / "cascadia" / "map" / "index.html",
        site_root / "cascadia" / "map" / "source_table.html",
        pages_repo / "cascadia" / "map" / "index.html",
        pages_repo / "cascadia" / "map" / "source_table.html",
        pages_repo / "cascadia" / "editions" / edition_date / "map.html",
        pages_repo / "cascadia" / "editions" / edition_date / "source_table.html",
    ]
    final_strings = "\n".join(read(path) for path in paths if path.exists())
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
    for needle in forbidden:
        assert needle not in final_strings


def test_normalize_only_dispatches_accepts_comma_and_repeat():
    assert normalize_only_dispatches(("cascadia", "gaza,cascadia")) == ("cascadia", "gaza")
