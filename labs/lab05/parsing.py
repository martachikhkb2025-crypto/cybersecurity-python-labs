"""Розбір HTML-сторінок у первинні записи (без читання файлів і аналізу)."""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd
from bs4 import BeautifulSoup, Tag

RAW_COLUMNS = [
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
]

CONTAINER_SELECTOR = "main#measurements"
CARD_SELECTOR = "main#measurements article.measurement"


class ParsingError(ValueError):
    """Структура сторінки не відповідає очікуваній."""


def _field_text(card: Tag, selector: str) -> str:
    """Текст першого елемента за селектором або порожній рядок."""
    element = card.select_one(selector)
    if element is None:
        return ""
    return element.get_text(" ", strip=True)


def _attribute(element: Tag | None, name: str) -> str:
    """Значення атрибута або порожній рядок, якщо елемента/атрибута немає."""
    if element is None:
        return ""
    value = element.get(name)
    return value if isinstance(value, str) else ""


def parse_page(html: str, source_file: str) -> pd.DataFrame:
    """Перетворює текст однієї сторінки на таблицю первинних записів.

    Кожна картка дає один рядок; значення x та y зберігаються як текст
    (з десятковою комою та позначками пропусків).
    """
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one(CONTAINER_SELECTOR) is None:
        raise ParsingError(f"{source_file}: не знайдено контейнер {CONTAINER_SELECTOR}")

    cards = soup.select(CARD_SELECTOR)
    if not cards:
        raise ParsingError(
            f"{source_file}: у контейнері немає карток article.measurement"
        )

    records = []
    for index, card in enumerate(cards, start=1):
        records.append(
            {
                "source_file": source_file,
                "card_index": index,
                "record_id": _attribute(card, "data-id").strip(),
                "observed_at": _attribute(card.select_one("time"), "datetime"),
                "group": _field_text(card, ".group"),
                "x": _field_text(card, ".x"),
                "y": _field_text(card, ".y"),
            }
        )
    return pd.DataFrame(records, columns=RAW_COLUMNS)


def parse_pages(pages: Iterable[tuple[str, str]]) -> pd.DataFrame:
    """Об'єднує записи кількох сторінок у порядку (source_file, html)."""
    frames = [parse_page(html, source_file) for source_file, html in pages]
    if not frames:
        raise ParsingError("не передано жодної сторінки")
    return pd.concat(frames, ignore_index=True)
