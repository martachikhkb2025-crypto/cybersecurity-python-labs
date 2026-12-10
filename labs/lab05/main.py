"""Аргументи та послідовність виконання лабораторної роботи №5."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from labs.lab05.analysis import (
    AnalysisError,
    build_summary,
    clean_records,
    get_variant_config,
    group_summary,
    quality_metrics,
)
from labs.lab05.parsing import ParsingError, parse_pages
from shared.student import VARIANT_NUMBER

PAGE_NAMES = ("page_1.html", "page_2.html")
OUTPUT_NAMES = ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json")


class RunError(Exception):
    """Зрозуміла користувачеві причина завершення з помилкою."""


def read_pages(input_dir: Path) -> list[tuple[str, str]]:
    """Читає page_1.html та page_2.html (UTF-8) у визначеному порядку."""
    pages = []
    for name in PAGE_NAMES:
        path = input_dir / name
        if not path.is_file():
            raise RunError(f"не знайдено вхідний файл: {path}")
        try:
            pages.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            raise RunError(f"файл {path} не є коректним UTF-8") from None
        except OSError as error:
            raise RunError(f"не вдалося прочитати {path}: {error.strerror}") from None
    return pages


def check_output_dir(output_dir: Path) -> None:
    """Не дозволяє перезаписувати попередні результати."""
    if output_dir.exists():
        if not output_dir.is_dir():
            raise RunError(f"{output_dir} існує і не є каталогом")
        if any(output_dir.iterdir()):
            raise RunError(
                f"каталог результатів {output_dir} не порожній; "
                "оберіть новий або порожній каталог (перезапис не виконується)"
            )


def analyse(input_dir: Path):
    """Читає, перевіряє та аналізує всі дані; нічого не записує."""
    config = get_variant_config(VARIANT_NUMBER)
    threshold = config["threshold"]

    raw = parse_pages(read_pages(input_dir))
    result = clean_records(raw)
    if result.clean.empty:
        raise RunError("після очищення не залишилося придатних рядків")

    quality = quality_metrics(len(raw), result)
    summary_table = group_summary(result.clean, threshold)
    summary = build_summary(result.clean, quality, VARIANT_NUMBER, threshold)
    return result, summary_table, summary


def write_outputs(output_dir: Path, result, summary_table, summary) -> None:
    """Записує чотири файли у UTF-8, CSV — без індексу pandas."""
    output_dir.mkdir(parents=True, exist_ok=True)
    result.clean.to_csv(
        output_dir / "clean.csv",
        index=False,
        encoding="utf-8",
        date_format="%Y-%m-%d",
    )
    result.rejected.to_csv(output_dir / "rejected.csv", index=False, encoding="utf-8")
    summary_table.round(4).to_csv(
        output_dir / "group_summary.csv", index=False, encoding="utf-8"
    )
    with (output_dir / "summary.json").open("w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Лабораторна робота №5")
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        check_output_dir(args.output_dir)
        result, summary_table, summary = analyse(args.input_dir)
    except (RunError, ParsingError, AnalysisError) as error:
        print(f"Помилка: {error}", file=sys.stderr)
        return 1

    try:
        write_outputs(args.output_dir, result, summary_table, summary)
    except (OSError, ValueError) as error:
        print(
            f"Помилка запису: {error}. Результат неповний: "
            f"перевірте каталог {args.output_dir}.",
            file=sys.stderr,
        )
        return 1

    quality = summary["quality"]
    print(
        f"Готово: {quality['clean_count']} чистих рядків, "
        f"файли {', '.join(OUTPUT_NAMES)} записано в {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
