"""Очищення, зведення та обчислення (pandas, NumPy, SciPy)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

VALID_GROUPS = ("group-1", "group-2", "group-3", "group-4")
MISSING_MARKER = "—"
MIN_PAIRS = 3

NUMBER_PATTERN = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"

# Налаштування лише варіанта 12: якість повітря, x — автомобілі за годину,
# y — концентрація PM2.5, мкг/м³, у відбір потрапляють записи з y >= 35.
VARIANT_CONFIG = {
    12: {
        "domain": "Якість повітря: погодинне спостереження поста",
        "x_label": "Автомобілів за годину",
        "y_label": "Концентрація PM2.5, мкг/м³",
        "threshold": 35.0,
    }
}


class AnalysisError(RuntimeError):
    """Помилка обчислення або порушення внутрішньої перевірки."""


def get_variant_config(variant_number: int) -> dict:
    """Налаштування варіанта; реалізовано лише власний варіант."""
    try:
        return VARIANT_CONFIG[variant_number]
    except KeyError:
        raise AnalysisError(
            f"для варіанта {variant_number} немає налаштувань у цій роботі"
        ) from None


@dataclass
class CleaningResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    duplicate_count: int


def _parse_numbers(text: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Повертає (числа, маска коректного формату).

    Пробіли по краях прибираються, десяткова кома замінюється крапкою.
    Нескінченності, NaN та довільний текст вважаються некоректними.
    """
    prepared = text.fillna("").str.strip().str.replace(",", ".", regex=False)
    well_formed = prepared.str.fullmatch(NUMBER_PATTERN).astype(bool)
    values = pd.to_numeric(prepared.where(well_formed), errors="coerce").astype(float)
    well_formed = well_formed & np.isfinite(values)
    return values.where(well_formed), well_formed


def clean_records(raw: pd.DataFrame) -> CleaningResult:
    """Застосовує правила розділу 3.3 у заданій послідовності."""
    record_id = raw["record_id"].fillna("").str.strip()
    observed_raw = raw["observed_at"].fillna("")
    group = raw["group"].fillna("").str.strip()
    x_text = raw["x"].fillna("").str.strip()
    y_text = raw["y"].fillna("").str.strip()

    # Крок 1: обов'язкові поля.
    date_shape = observed_raw.str.fullmatch(DATE_PATTERN).astype(bool)
    observed = pd.to_datetime(
        observed_raw.where(date_shape), format="%Y-%m-%d", errors="coerce"
    )
    # Крок 2: числові поля.
    x_value, x_ok = _parse_numbers(x_text)
    y_value, y_ok = _parse_numbers(y_text)
    y_missing = y_text.isin(["", MISSING_MARKER])  # дозволений пропуск

    problems = {
        "record_id: порожній ідентифікатор": record_id == "",
        "observed_at: не є реальною датою у форматі YYYY-MM-DD": observed.isna(),
        "group: недопустима група (очікується group-1 … group-4)": ~group.isin(
            VALID_GROUPS
        ),
        "x: відсутнє значення": x_text == "",
        "x: некоректний числовий текст": (x_text != "") & ~x_ok,
        "x: від'ємне число": x_ok & (x_value < 0),
        "y: некоректний числовий текст": ~y_missing & ~y_ok,
        "y: від'ємне число": y_ok & (y_value < 0),
    }
    problem_frame = pd.DataFrame(problems, index=raw.index)
    reasons = pd.Series(
        [
            "; ".join(name for name, bad in row.items() if bad)
            for _, row in problem_frame.iterrows()
        ],
        index=raw.index,
        dtype=str,
    )
    invalid = reasons != ""

    # Крок 3: відхилені рядки зі первинними полями та причиною.
    rejected = raw.loc[invalid].copy()
    rejected["reason"] = reasons.loc[invalid]
    rejected = rejected.reset_index(drop=True)

    # Крок 4: дублікати за record_id серед придатних (перша поява залишається).
    valid = pd.DataFrame(
        {
            "source_file": raw["source_file"],
            "card_index": raw["card_index"],
            "record_id": record_id,
            "observed_at": observed,
            "group": group,
            "x": x_value,
            "y": y_value.where(~y_missing),  # пропуск лишається NaN
        }
    ).loc[~invalid]
    is_duplicate = valid.duplicated(subset="record_id", keep="first")
    clean = valid.loc[~is_duplicate].reset_index(drop=True)

    return CleaningResult(
        clean=clean, rejected=rejected, duplicate_count=int(is_duplicate.sum())
    )


def quality_metrics(raw_count: int, result: CleaningResult) -> dict[str, int]:
    """Показники якості з перевіркою рівності balance."""
    metrics = {
        "raw_count": int(raw_count),
        "rejected_count": len(result.rejected),
        "duplicate_count": int(result.duplicate_count),
        "clean_count": len(result.clean),
        "missing_y_count": int(result.clean["y"].isna().sum()),
    }
    balance = (
        metrics["rejected_count"] + metrics["duplicate_count"] + metrics["clean_count"]
    )
    if metrics["raw_count"] != balance:
        raise AnalysisError(
            "порушено рівність raw_count = rejected_count + "
            f"duplicate_count + clean_count ({metrics['raw_count']} != {balance})"
        )
    return metrics


def group_summary(clean: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Зведення за групами: groupby + agg."""
    columns = [
        "group",
        "rows",
        "known_y",
        "missing_y",
        "mean_y",
        "median_y",
        "above_count",
    ]
    if clean.empty:
        return pd.DataFrame(columns=columns)

    grouped = clean.groupby("group")["y"]
    summary = grouped.agg(
        rows="size", known_y="count", mean_y="mean", median_y="median"
    )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    # NaN >= T дає False, тому невідомі y не потрапляють у above_count.
    above = (clean["y"] >= threshold).groupby(clean["group"]).sum()
    summary["above_count"] = above.astype(int)
    summary = summary.reset_index().sort_values("group").reset_index(drop=True)
    return summary[columns]


def numpy_summary(clean: pd.DataFrame) -> dict[str, float | None]:
    """Середнє та стандартне відхилення (ddof=0) усіх відомих y."""
    values = clean["y"].dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"mean_y": None, "std_y": None}
    mean = float(np.mean(values))
    std = float(np.std(values, ddof=0))
    if not (np.isfinite(mean) and np.isfinite(std)):
        raise AnalysisError(
            "помилка обчислення: середнє або стандартне відхилення не є скінченним"
        )
    return {"mean_y": mean, "std_y": std}


def correlation_result(x, y) -> dict:
    """Пірсон за повними парами: pairs, r, status."""
    x_arr = np.asarray(x, dtype=float)
    y_arr = np.asarray(y, dtype=float)
    mask = ~np.isnan(x_arr) & ~np.isnan(y_arr)
    x_pairs, y_pairs = x_arr[mask], y_arr[mask]
    pairs = int(mask.sum())

    if pairs < MIN_PAIRS:
        return {"pairs": pairs, "r": None, "status": "insufficient_data"}
    if np.all(x_pairs == x_pairs[0]) or np.all(y_pairs == y_pairs[0]):
        return {"pairs": pairs, "r": None, "status": "constant_input"}

    r = float(stats.pearsonr(x_pairs, y_pairs).statistic)
    if not np.isfinite(r):
        raise AnalysisError("помилка обчислення: коефіцієнт кореляції не є скінченним")
    return {"pairs": pairs, "r": r, "status": "ok"}


def correlations(clean: pd.DataFrame) -> dict:
    """Кореляція для всього набору та окремо для кожної групи."""
    by_group = {
        name: correlation_result(part["x"], part["y"])
        for name, part in clean.groupby("group", sort=True)
    }
    return {"overall": correlation_result(clean["x"], clean["y"]), "by_group": by_group}


def build_summary(
    clean: pd.DataFrame, quality: dict, variant_number: int, threshold: float
) -> dict:
    """Структура summary.json (розділ 6.2)."""
    return {
        "variant": variant_number,
        "threshold": threshold,
        "quality": quality,
        "numpy_summary": numpy_summary(clean),
        "correlation": correlations(clean),
    }
