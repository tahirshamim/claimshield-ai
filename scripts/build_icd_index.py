"""Build data/icd10cm/codes.parquet from the official CDC ICD-10-CM FY2027 order file.

Download "icd10cm-code-descriptions-2027.zip" from the CDC NCHS ICD-10-CM files page
into data/raw/ first.
"""

import sys
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "raw" / "icd10cm-code-descriptions-2027.zip"
TARGET = ROOT / "data" / "icd10cm" / "codes.parquet"


def parse_order_file(text: str) -> pd.DataFrame:
    """Fixed-width columns: code at 7-13, billable flag at 15, long description from 78."""
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        code = line[6:13].strip()
        dotted = f"{code[:3]}.{code[3:]}" if len(code) > 3 else code
        rows.append((dotted, line[77:].strip(), line[14] == "1"))
    return pd.DataFrame(rows, columns=["code", "description", "is_billable"])


def main() -> None:
    if not SOURCE.exists():
        sys.exit(f"Missing {SOURCE}")
    with zipfile.ZipFile(SOURCE) as archive:
        name = next(n for n in archive.namelist() if n.endswith("icd10cm-order-2027.txt"))
        codes = parse_order_file(archive.read(name).decode("utf-8"))
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    codes.to_parquet(TARGET, index=False, compression="zstd")
    print(f"{len(codes):,} codes ({codes.is_billable.sum():,} billable), "
          f"{TARGET.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
