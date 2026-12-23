import io
import zipfile
from types import SimpleNamespace

from scripts import import_asins as ia
from app.providers.amazon_sp.eligibility import EligibilityStatus


def test_extract_from_csv_and_xlsx():
    csv = b"\xef\xbb\xbfASIN,Brand\nB0AAAAAAA1,Foo\nb0aaaaaaa2,Bar\nB0AAAAAAA1,Foo\nnot-an-asin\n"
    assert ia.extract_asins(csv, "list.csv") == ["B0AAAAAAA1", "B0AAAAAAA2"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", "<sst><si><t>B0BBBBBBB1</t></si><si><t>Brand</t></si></sst>")
        z.writestr("xl/worksheets/sheet1.xml", "<sheetData><c><v>B0BBBBBBB2</v></c></sheetData>")
    assert sorted(ia.extract_asins(buf.getvalue(), "list.xlsx")) == ["B0BBBBBBB1", "B0BBBBBBB2"]


def test_run_tags_brands(tmp_path, monkeypatch):
    monkeypatch.setattr(ia.ls, "BRAND_STATS", tmp_path / "b.json")
    monkeypatch.setattr(ia, "catalog_lookup", lambda s, asins: {"B0AAAAAAA1": {"brand": "OpenCo"},
                                                               "B0AAAAAAA2": {"brand": "ApplyCo"},
                                                               "B0AAAAAAA3": {"brand": "ClosedCo"}})
    monkeypatch.setattr(ia.ls, "_eligibility_map", lambda asins: {
        "B0AAAAAAA1": SimpleNamespace(status=EligibilityStatus.ELIGIBLE, reasons=[]),
        "B0AAAAAAA2": SimpleNamespace(status=EligibilityStatus.NOT_ELIGIBLE,
                                      reasons=["Approval required | Request approval: https://sc/approve?asin=B0AAAAAAA2"]),
        "B0AAAAAAA3": SimpleNamespace(status=EligibilityStatus.NOT_ELIGIBLE, reasons=["Not accepting applications"])})
    out = ia.run(["B0AAAAAAA1", "B0AAAAAAA2", "B0AAAAAAA3"])
    assert out["outcome"] == {"eligible": 1, "apply": 1, "closed": 1}
    assert out["open"] == ["OpenCo"] and out["apply"] == ["ApplyCo"]
    stats = ia.ls._load_brand_stats()
    assert stats["ApplyCo"]["source"] == "auto-ungate list"


def test_tcode_flag_and_report_groups(tmp_path, monkeypatch):
    monkeypatch.setattr(ia.ls, "BRAND_STATS", tmp_path / "b.json")
    elig = {"B0AAAAAAA1": SimpleNamespace(status=EligibilityStatus.NOT_ELIGIBLE, reasons=[
                "Transparency serial number barcodes required | Request approval: https://sc/approve?asin=B0AAAAAAA1"]),
            "B0AAAAAAA2": SimpleNamespace(status=EligibilityStatus.NOT_ELIGIBLE, reasons=[
                "You need approval to list in this brand | Request approval: https://sc/approve?asin=B0AAAAAAA2"]),
            "B0AAAAAAA3": SimpleNamespace(status=EligibilityStatus.ELIGIBLE, reasons=[])}
    stats = ia.ls._record_brand_stats({"B0AAAAAAA1": {"brand": "TCo"}, "B0AAAAAAA2": {"brand": "GCo"},
                                       "B0AAAAAAA3": {"brand": "OCo"}}, elig)
    assert stats["TCo"]["tcode"] is True and "tcode" not in stats["GCo"]
    from scripts.ungate_report import groups
    g = groups(stats)
    assert [b for b, _ in g["tcode"]] == ["TCo"] and [b for b, _ in g["apply"]] == ["GCo"]
    assert [b for b, _ in g["open"]] == ["OCo"]
