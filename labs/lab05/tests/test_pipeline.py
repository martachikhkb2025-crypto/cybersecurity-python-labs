"""Автоматизовані перевірки лабораторної роботи №5 (без мережі)."""

import json
from pathlib import Path

import pandas as pd
import pytest

from labs.lab05.analysis import (
    build_summary,
    clean_records,
    correlation_result,
    group_summary,
    quality_metrics,
)
from labs.lab05.main import main
from labs.lab05.parsing import ParsingError, parse_page

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "variant_12"


def card(record_id="T-1", date="2026-10-19", group="group-1", x="1", y="10"):
    return (
        f'<article class="measurement" data-id="{record_id}">'
        f'<time datetime="{date}">Дата: {date}</time>'
        f'<span class="group"> {group} </span>'
        f'<span class="x"> {x} </span><span class="y"> {y} </span></article>'
    )


def page(*cards):
    return (
        '<html><body><aside><span class="y">999999</span>Не запис</aside>'
        f'<main id="measurements">{"".join(cards)}</main></body></html>'
    )


def raw_from(*cards, name="page_1.html"):
    return parse_page(page(*cards), name)


def test_parse_page_reads_card_and_skips_outside_element():
    frame = raw_from(card("A-1", x="3,5", y="12,25"))
    assert len(frame) == 1  # елемент поза контейнером не стає записом
    row = frame.iloc[0]
    assert row["source_file"] == "page_1.html"
    assert row["card_index"] == 1
    assert row["record_id"] == "A-1"
    assert row["observed_at"] == "2026-10-19"
    assert row["group"] == "group-1"
    assert row["x"] == "3,5"  # десяткова кома зберігається
    assert row["y"] == "12,25"
    assert "999999" not in set(frame["y"])


def test_parse_page_without_container_raises():
    with pytest.raises(ParsingError):
        parse_page("<html><body><p>порожньо</p></body></html>", "page_1.html")


def test_cleaning_converts_decimal_comma_keeps_missing_rejects_error():
    raw = raw_from(
        card("A-1", x="1,5", y="2,5"),
        card("A-2", x="2", y="—"),
        card("A-3", x="3", y="abc"),
    )
    result = clean_records(raw)
    assert list(result.clean["record_id"]) == ["A-1", "A-2"]
    assert result.clean["x"].iloc[0] == pytest.approx(1.5)
    assert result.clean["y"].iloc[0] == pytest.approx(2.5)
    assert pd.isna(result.clean["y"].iloc[1])  # пропуск збережено, не нуль
    assert list(result.rejected["record_id"]) == ["A-3"]
    assert "y" in result.rejected["reason"].iloc[0]


def test_cleaning_rejects_bad_required_fields():
    raw = raw_from(
        card("", x="1"),
        card("B-2", date="2026-02-30"),
        card("B-3", group="group-9"),
        card("B-4", x="-1"),
        card("B-5", x=""),
    )
    result = clean_records(raw)
    assert result.clean.empty
    assert len(result.rejected) == 5
    assert (result.rejected["reason"] != "").all()


def test_duplicate_id_keeps_first_and_counts_separately():
    raw = pd.concat(
        [
            raw_from(card("D-1", y="10"), card("D-2", y="20")),
            raw_from(card("D-1", y="99"), name="page_2.html"),
        ],
        ignore_index=True,
    )
    result = clean_records(raw)
    assert result.duplicate_count == 1
    assert len(result.clean) == 2
    first = result.clean[result.clean["record_id"] == "D-1"].iloc[0]
    assert first["y"] == pytest.approx(10)
    assert first["source_file"] == "page_1.html"
    quality = quality_metrics(len(raw), result)
    assert quality["raw_count"] == 3
    assert quality["duplicate_count"] == 1
    assert quality["clean_count"] == 2


def test_control_example_section_6_2():
    raw = raw_from(
        card("E-1", x="1", y="10"),
        card("E-2", x="2", y=""),
        card("E-3", x="3", y="30"),
    )
    result = clean_records(raw)
    clean = result.clean
    summary = group_summary(clean, threshold=30)
    row = summary.iloc[0]
    assert row["group"] == "group-1"
    assert row["rows"] == 3
    assert row["known_y"] == 2
    assert row["missing_y"] == 1
    assert row["mean_y"] == pytest.approx(20)
    assert row["median_y"] == pytest.approx(20)
    assert row["above_count"] == 1  # лише y = 30 досягає порога

    quality = quality_metrics(len(raw), result)
    full = build_summary(clean, quality, variant_number=12, threshold=30)
    assert full["numpy_summary"]["mean_y"] == pytest.approx(20)
    assert full["numpy_summary"]["std_y"] == pytest.approx(10)
    assert full["correlation"]["overall"] == {
        "pairs": 2,
        "r": None,
        "status": "insufficient_data",
    }
    assert full["correlation"]["by_group"]["group-1"]["status"] == "insufficient_data"
    json.dumps(full, allow_nan=False)  # у JSON немає NaN


def test_all_y_missing_group_has_empty_stats_and_zero_above():
    raw = raw_from(card("F-1", y=""), card("F-2", x="2", y="—"))
    summary = group_summary(clean_records(raw).clean, threshold=35)
    row = summary.iloc[0]
    assert pd.isna(row["mean_y"]) and pd.isna(row["median_y"])
    assert row["above_count"] == 0


def test_pearson_perfect_negative():
    result = correlation_result([1, 2, 3], [3, 2, 1])
    assert result["status"] == "ok"
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(-1)


def test_pearson_constant_input():
    result = correlation_result([5, 5, 5, 5], [1, 2, 3, 4])
    assert result == {"pairs": 4, "r": None, "status": "constant_input"}


def test_variant_12_full_run(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["--input-dir", str(DATA_DIR), "--output-dir", str(out)]) == 0
    assert "Готово" in capsys.readouterr().out
    for name in ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json"):
        assert (out / name).is_file()

    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["variant"] == 12
    assert summary["threshold"] == 35
    assert summary["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    overall = summary["correlation"]["overall"]
    assert overall["pairs"] == 32
    assert overall["status"] == "ok"
    assert overall["r"] == pytest.approx(-0.7828833575165498)
    assert summary["correlation"]["by_group"]["group-4"]["status"] == "constant_input"

    groups = pd.read_csv(out / "group_summary.csv")
    assert list(groups["rows"]) == [9, 9, 8, 8]
    assert list(groups["known_y"]) == [8, 8, 8, 8]


def test_nonempty_output_dir_is_not_overwritten(tmp_path, capsys):
    (tmp_path / "old.txt").write_text("збережено", encoding="utf-8")
    assert main(["--input-dir", str(DATA_DIR), "--output-dir", str(tmp_path)]) == 1
    assert (tmp_path / "old.txt").read_text(encoding="utf-8") == "збережено"
    assert not (tmp_path / "clean.csv").exists()
    assert "не порожній" in capsys.readouterr().err


def test_missing_input_file_fails_without_outputs(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["--input-dir", str(tmp_path), "--output-dir", str(out)]) == 1
    assert not out.exists()
    assert "page_1.html" in capsys.readouterr().err
