from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from bluefern_dispatches import operational_status_exporter as exporter
from scripts import blue_fern_operator as operator

DAY = "2026-12-18"
NOW = "2026-12-18T21:00:00Z"


def test_operator_gaza_refresh_never_looks_up_food_or_uses_shared_export(monkeypatch, tmp_path):
    source = tmp_path / "only-gaza"
    checkout = tmp_path / "status"
    source.mkdir()
    checkout.mkdir()

    def reject(*args, **kwargs):
        pytest.fail("Gaza-only refresh accessed a retired desk or shared builder")

    monkeypatch.setattr(operator, "export_status", reject)
    for fn in ("build_food_line_status", "build_care_line_status", "build_ice_status", "build_system_status"):
        monkeypatch.setattr(exporter, fn, reject)
    markers = {}
    for topic in ("food-line", "care-line", "ice", "system"):
        p = checkout / "ops" / "status" / topic / "latest.json"
        p.parent.mkdir(parents=True)
        p.write_bytes(b'{"keep":true}\n')
        markers[p] = (p.read_bytes(), p.stat().st_mtime_ns)
    before = {p.relative_to(checkout).as_posix() for p in checkout.rglob("*") if p.is_file()}
    result = operator._export_refresh_payload(
        dispatch="gaza", runner_root=source, destination_root=checkout,
        date=DAY, started=NOW, config=SimpleNamespace(dispatches={}),
    )
    expected = set(operator._refresh_status_export_scope("gaza", DAY))
    assert expected == {"ops/status/gaza/latest.json", f"ops/status/gaza/history/{DAY}.json"}
    assert set(result["paths"]) == expected
    assert set(result) == {"gaza", "paths"}
    after = {p.relative_to(checkout).as_posix() for p in checkout.rglob("*") if p.is_file()}
    assert after - before == expected
    for p, baseline in markers.items():
        assert (p.read_bytes(), p.stat().st_mtime_ns) == baseline
    for p in expected:
        record = json.loads((checkout / p).read_bytes())
        assert record["dispatch"] == "gaza"
        assert record["last_exported_at"] == NOW


@pytest.mark.parametrize("invalid", ["2026-12-8", "2026-02-30"])
def test_gaza_refresh_rejects_invalid_date_without_writing(tmp_path, invalid):
    source = tmp_path / "source"
    destination = tmp_path / "dest"
    source.mkdir()
    destination.mkdir()
    with pytest.raises(exporter.ExportError, match="invalid Gaza status date"):
        exporter.export_gaza_status(
            source_root=source, status_checkout=destination, date=invalid,
            evaluated_at=NOW, exported_at=NOW,
        )
    assert list(destination.iterdir()) == []


def test_other_refresh_still_calls_shared_exporter(monkeypatch, tmp_path):
    food = tmp_path / "food"
    ice = tmp_path / "ice"
    checkout = tmp_path / "checkout"
    calls = []
    monkeypatch.setattr(operator, "export_status", lambda **kw: calls.append(kw) or {"paths": []})
    operator._export_refresh_payload(
        dispatch="ice", runner_root=ice, destination_root=checkout,
        date=DAY, started=NOW, config=SimpleNamespace(dispatches={"food-line": SimpleNamespace(runner_root=food)}),
    )
    assert calls[0]["source_root"] == food.resolve()
    assert calls[0]["ice_source_root"] == ice.resolve()
