# Лабораторна робота №5. Прикладні бібліотеки Python для аналізу даних та парсингу

## Варіант 12

- Предметна сфера: якість повітря, погодинне спостереження поста.
- `x` — автомобілів за годину; `y` — концентрація PM2.5, мкг/м³.
- Правило відбору: `y >= T`, де `T = 35`.
- Номер варіанта береться з `shared/student.py` (`VARIANT_NUMBER = 12`).

Дані синтетичні й навчальні; пороги є параметрами вправи, а не нормативами.

## Встановлення

Python 3.12 або новіший. З кореня репозиторію:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Запуск

```bash
python -m labs.lab05.main --input-dir labs/lab05/data/variant_12 --output-dir labs/lab05/results/run_01
```

Каталог результатів має бути новим або порожнім; непорожній каталог не
перезаписується (програма завершується з кодом 1). Для наступного запуску
оберіть інший каталог, наприклад `labs/lab05/results/run_02`.

## Вихідні файли

| Файл | Вміст |
| --- | --- |
| `clean.csv` | придатні рядки без дублікатів (пропуск `y` — порожня комірка) |
| `rejected.csv` | непридатні рядки з первинними полями та колонкою `reason` |
| `group_summary.csv` | зведення за групами: `rows`, `known_y`, `missing_y`, `mean_y`, `median_y`, `above_count` |
| `summary.json` | варіант, поріг, показники якості, NumPy-характеристики, кореляція Пірсона |

## Структура

- `parsing.py` — HTML → первинні записи (`parse_page`), без читання файлів.
- `analysis.py` — очищення, зведення, NumPy, кореляція.
- `main.py` — аргументи, читання файлів, порядок виконання, обробка помилок.
- `tests/test_pipeline.py` — pytest-перевірки без звернення до мережі.

## Перевірка

```bash
python -m pytest labs/lab05/tests -q
ruff check labs/lab05
ruff format --check labs/lab05
```
