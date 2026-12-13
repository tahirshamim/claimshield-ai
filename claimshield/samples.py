"""Sample claims for the demo dropdown."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from claimshield.config import DATA_DIR

SAMPLES_DIR = DATA_DIR / "samples"


@dataclass(frozen=True)
class Sample:
    title: str
    paths: list[Path]
    form: dict = field(default_factory=dict)

    def files(self) -> list[tuple[str, bytes]]:
        return [(p.name, p.read_bytes()) for p in self.paths]


def list_samples() -> dict[str, Sample]:
    """Synthetic claim packs first, then single MTSamples reports, scans and phone photos."""
    samples = {}
    for info_path in sorted((SAMPLES_DIR / "claims").glob("*/claim.json")):
        form = json.loads(info_path.read_text(encoding="utf-8"))
        sample = Sample(form.pop("title"), sorted(info_path.parent.glob("*.pdf")), form)
        samples[sample.title] = sample
    folders = (
        ("mtsamples", "Single report"), ("scanned", "Scanned image"), ("phone_photos", "Phone photo"),
    )
    for folder, label in folders:
        for path in sorted((SAMPLES_DIR / folder).glob("*.*")):
            title = f"{label}: {path.stem.replace('_', ' ')}"
            samples[title] = Sample(title, [path])
    return samples
