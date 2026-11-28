"""Факты о зашифрованном типе из данных проекта: ткань (results/tissues_result.csv) и число
образцов (data/meta_tissues_hidden.csv). Нужна критику, чтобы сверять числа заметки с файлами.

    python3 scenario/facts.py 5          # код 0, если типу соответствует ровно одна ткань
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pipeline import load_meta  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("использование: python3 scenario/facts.py <номер типа 1–5>")
        return 2
    t = int(sys.argv[1])
    meta = load_meta(ROOT / "data" / "meta_tissues_hidden.csv").astype(int)
    res = pd.read_csv(ROOT / "results" / "tissues_result.csv")
    res["sample_id"] = res["sample_id"].astype(str)
    ids = meta.index[meta == t]
    if len(ids) == 0:
        print(f"тип {t}: в метаданных нет образцов")
        return 1
    tissues = sorted(res.set_index("sample_id").loc[ids, "tissue"].astype(str).unique())
    print(f"тип {t}: ткань {', '.join(tissues)}; образцов {len(ids)}")
    return 0 if len(tissues) == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
