"""Copy the selected MTSamples reports from data/raw/mtsamples.csv into data/samples/.

Holdout reports simulate unseen judge uploads: never tune prompts or rules on them.
"""

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"

# file name -> row number in mtsamples.csv
SELECTED = {
    "appendectomy_1": 654, "appendectomy_2": 1222,
    "cholecystectomy_1": 3513, "cholecystectomy_2": 644,
    "c_section": 578, "vaginal_delivery": 326,
    "coronary_angiography": 735, "angioplasty": 354,
    "knee_replacement": 251, "hip_replacement": 259,
    "pneumonia": 3227, "dialysis": 3017,
    "excluded_rhinoplasty": 384, "excluded_teeth_extraction": 300,
    "not_covered_hernia_repair": 101,
}
HOLDOUT = {
    "holdout_1": 656, "holdout_2": 637, "holdout_3": 920, "holdout_4": 1161, "holdout_5": 1423,
}


def restore_lines(text: str) -> str:
    """The CSV joined lines with commas; put the line breaks back."""
    text = re.sub(r"(?<=[.:;)]),\s*(?=\S)", "\n", text)
    text = re.sub(r",\s*(?=\d{1,2}\.\s)", "\n", text)
    text = re.sub(r",\s*(?=[A-Z][A-Z /&()-]{3,}:)", "\n", text)
    return re.sub(r"[ \t]+", " ", text).strip() + "\n"


def main() -> None:
    source = ROOT / "data" / "raw" / "mtsamples.csv"
    if not source.exists():
        sys.exit(f"Missing {source}. Download tboyle10/medicaltranscriptions from Kaggle.")
    reports = pd.read_csv(source, index_col=0)["transcription"]
    for folder, chosen in (("mtsamples", SELECTED), ("holdout", HOLDOUT)):
        target = SAMPLES / folder
        target.mkdir(parents=True, exist_ok=True)
        for name, row in chosen.items():
            text = restore_lines(reports[row])
            (target / f"{name}.txt").write_text(text, encoding="utf-8", newline="\n")
        print(f"{folder}: {len(chosen)} reports")


if __name__ == "__main__":
    main()
