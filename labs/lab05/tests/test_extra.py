"""Додаткові перевірки: межа порога, нуль, великі значення, помилки запуску."""

import json

import pandas as pd
import pytest

from labs.lab05 import main as main_module
from labs.lab05.analysis import (
    AnalysisError,
    clean_records,
    correlation_result,
    group_summary,
    quality_metrics,
)
from labs.lab05.main import main
from labs.lab05.parsing import ParsingError, parse_page, parse_pages


def card(record_id="T-1", date="2026-10-19", group="group-1", x="1", y="10"):
    y_tag = "" if y is None else f'<span class="y"> {y} </span>'
    return (
        f'<article class="measurement" data-id="{record_id}">'
        f'<time datetime="{date}">Дата: {date}</time>'
        f'<span class="group"> {group} </span>'
        f'<span class="x"> {x} </span>{y_tag}</article>'
    )


def page(*cards):
    return (
        '<html><body><aside><span class="y">999999</span>Не запис</aside>'
        f'<main id="measurements">{"".join(cards)}</main></body></html>'
    )


def raw_from(*cards, name="page_1.html"):
    return parse_page(page(*cards), name)


def write_inputs(folder, first=None, second=None):
    folder.mkdir(parents=True, exist_ok=True)
    first = first or [card("A", "2026-10-01", "group-1", "1", "10")]
    second = second or [card("B", "2026-10-02", "group-1", "2", "40")]
    (folder / "page_1.html").write_text(page(*first), encoding="utf-8")
    (folder / "page_2.html").write_text(page(*second), encoding="utf-8")


def test_missing_fields_become_empty_strings():
    html = (
        '<main id="measurements"><article class="measurement">'
        '<span class="group">group-1</span></article></main>'
    )
    row = parse_page(html, "page_1.html").iloc[0]
    assert row["record_id"] == ""
    assert row["observed_at"] == ""
    assert row["x"] == ""
    assert row["y"] == ""


def test_container_without_cards_raises():
    with pytest.raises(ParsingError):
        parse_page('<main id="measurements"><p>немає</p></main>', "page_1.html")


def test_pages_are_joined_in_given_order():
    pages = [
        ("page_1.html", page(card("A"))),
        ("page_2.html", page(card("B"))),
    ]
    frame = parse_pages(pages)
    assert frame["source_file"].tolist() == ["page_1.html", "page_2.html"]
    assert frame["card_index"].tolist() == [1, 1]


@pytest.mark.parametrize("missing", ["", "\u2014", "   "])
def test_missing_y_is_kept(missing):
    result = clean_records(raw_from(card(y=missing)))
    assert len(result.clean) == 1
    assert pd.isna(result.clean["y"].iloc[0])
    assert result.rejected.empty


def test_zero_is_a_known_value():
    result = clean_records(raw_from(card(x="0", y="0")))
    assert result.clean["x"].tolist() == [0.0]
    assert result.clean["y"].tolist() == [0.0]


def test_large_correct_value_is_not_rejected():
    result = clean_records(raw_from(card(y="9999,5")))
    assert result.clean["y"].tolist() == [9999.5]


@pytest.mark.parametrize(
    "bad",
    [
        card(y="abc"),
        card(y="-5"),
        card(y="NaN"),
        card(y="inf"),
        card(x="abc"),
        card(x="-1"),
        card(x=""),
        card(x="nan"),
        card(record_id=" "),
        card(date="2026-02-30"),
        card(date="2026-1-5"),
        card(date="19.10.2026"),
        card(group="group-5"),
        card(group=""),
    ],
)
def test_bad_rows_are_rejected(bad):
    result = clean_records(raw_from(bad))
    assert result.clean.empty
    assert len(result.rejected) == 1
    assert result.duplicate_count == 0


def test_invalid_first_appearance_is_not_the_kept_one():
    result = clean_records(raw_from(card("A", y="abc"), card("A", y="30")))
    assert result.clean["y"].tolist() == [30.0]
    assert len(result.rejected) == 1
    assert result.duplicate_count == 0


def test_quality_counts_add_up():
    raw = raw_from(
        card("A"), card("A"), card("B", y="abc"), card("C", y=""), card("D", x="x")
    )
    result = clean_records(raw)
    assert quality_metrics(len(raw), result) == {
        "raw_count": 5,
        "rejected_count": 2,
        "duplicate_count": 1,
        "clean_count": 2,
        "missing_y_count": 1,
    }


def test_quality_mismatch_raises():
    raw = raw_from(card("A"))
    result = clean_records(raw)
    result.duplicate_count += 1
    with pytest.raises(AnalysisError):
        quality_metrics(len(raw), result)


@pytest.mark.parametrize(("y", "expected"), [("34,99", 0), ("35", 1), ("35,01", 1)])
def test_threshold_boundary_is_inclusive(y, expected):
    clean = clean_records(raw_from(card(y=y))).clean
    assert group_summary(clean, 35)["above_count"].tolist() == [expected]


def test_group_summary_sorted_by_group():
    clean = clean_records(
        raw_from(card("A", group="group-3"), card("B", group="group-1"))
    ).clean
    assert group_summary(clean, 35)["group"].tolist() == ["group-1", "group-3"]


def test_pearson_uses_complete_pairs_only():
    result = correlation_result([1, 2, 3, 4], [2, None, 6, 8])
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(1.0)


def test_pearson_constant_y():
    assert correlation_result([1, 2, 3], [7, 7, 7])["status"] == "constant_input"


def test_pearson_checks_pair_count_before_constant():
    assert correlation_result([5, 5], [1, 2])["status"] == "insufficient_data"


def test_all_y_missing_in_summary():
    from labs.lab05.analysis import numpy_summary

    clean = clean_records(raw_from(card("A", y=""), card("B", y=""))).clean
    assert numpy_summary(clean) == {"mean_y": None, "std_y": None}


def run(capsys, input_dir, output_dir):
    code = main(["--input-dir", str(input_dir), "--output-dir", str(output_dir)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_pages_are_read_in_fixed_order(tmp_path, capsys):
    write_inputs(tmp_path / "in")
    run(capsys, tmp_path / "in", tmp_path / "out")
    lines = (tmp_path / "out" / "clean.csv").read_text("utf-8").splitlines()
    assert lines[1].startswith("page_1.html,1,A,2026-10-01")
    assert lines[2].startswith("page_2.html,1,B,2026-10-02")


def test_rejected_file_has_header_even_if_empty(tmp_path, capsys):
    write_inputs(tmp_path / "in")
    run(capsys, tmp_path / "in", tmp_path / "out")
    header = (tmp_path / "out" / "rejected.csv").read_text("utf-8").splitlines()[0]
    assert header == "source_file,card_index,record_id,observed_at,group,x,y,reason"


def test_input_not_utf8(tmp_path, capsys):
    write_inputs(tmp_path / "in")
    (tmp_path / "in" / "page_1.html").write_bytes("Привіт".encode("cp1251"))
    code, _, err = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code == 1
    assert "UTF-8" in err
    assert not (tmp_path / "out").exists()


def test_wrong_page_structure(tmp_path, capsys):
    write_inputs(tmp_path / "in")
    (tmp_path / "in" / "page_1.html").write_text("<html></html>", encoding="utf-8")
    code, _, err = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code == 1
    assert "Traceback" not in err
    assert not (tmp_path / "out").exists()


def test_no_clean_rows_gives_error(tmp_path, capsys):
    bad = [card("", "2026-10-01", "group-1", "1", "10")]
    write_inputs(tmp_path / "in", first=bad, second=bad)
    code, _, err = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code == 1
    assert "придатних" in err
    assert not (tmp_path / "out").exists()


def test_all_y_missing_is_not_a_run_error(tmp_path, capsys):
    first = [card("A", "2026-10-01", "group-1", "1", "")]
    second = [card("B", "2026-10-02", "group-1", "2", "\u2014")]
    write_inputs(tmp_path / "in", first=first, second=second)
    code, _, _ = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code == 0
    summary = json.loads((tmp_path / "out" / "summary.json").read_text("utf-8"))
    assert summary["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert summary["correlation"]["overall"]["status"] == "insufficient_data"


def test_write_failure_is_reported(tmp_path, capsys, monkeypatch):
    write_inputs(tmp_path / "in")

    def broken_to_csv(self, *args, **kwargs):
        message = "disk full"
        raise OSError(message)

    monkeypatch.setattr(pd.DataFrame, "to_csv", broken_to_csv)
    code, out, err = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code == 1
    assert "неповний" in err
    assert "Готово" not in out
    assert "Traceback" not in err


def test_unsupported_variant(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(main_module, "VARIANT_NUMBER", 3)
    write_inputs(tmp_path / "in")
    code, _, err = run(capsys, tmp_path / "in", tmp_path / "out")
    assert code != 0
    assert "Traceback" not in err
    assert not (tmp_path / "out").exists()


def test_missing_arguments_exit_code_2(capsys):
    with pytest.raises(SystemExit) as info:
        main([])
    assert info.value.code == 2
