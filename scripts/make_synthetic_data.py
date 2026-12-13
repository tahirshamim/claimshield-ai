"""Generate clearly labeled SYNTHETIC claim packs and claims history. No real patient data.

Each pack in data/samples/claims/<name>/ has PDF documents and a claim.json with the form values.
"""

import csv
import json
import random
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so "python scripts/make_synthetic_data.py" finds the package

from claimshield.policy import load_policy  # noqa: E402

PACKS = ROOT / "data" / "samples" / "claims"
LABEL = "SYNTHETIC DOCUMENT - DEMO DATA ONLY - NOT A REAL PATIENT"
HOSPITAL = "Demo General Hospital, Lahore (fictional)"


def patient(name: str, age: int, sex: str, mr: str) -> str:
    return (f"Patient Name: {name}\nAge: {age} years    Sex: {sex}\n"
            f"MR No: {mr}    CNIC: 00000-0000000-0\nPhone: 0300-0000000")


def bill(who: str, number: str, day: str, items: list[tuple[str, int]]) -> str:
    rows = "\n".join(f"{name:<44}{amount:>12,}" for name, amount in items)
    total = sum(amount for _, amount in items)
    return (f"ITEMIZED BILL\nBill No: {number}    Date: {day}\n{who}\n\n"
            f"{'Description':<44}{'PKR':>12}\n{rows}\n\n{'TOTAL BILLED AMOUNT (PKR)':<44}{total:>12,}")


AHMED = patient("Ahmed R. Khan", 28, "Male", "MR-10021")
SARA = patient("Sara B. Malik", 62, "Female", "MR-10034")
TARIQ = patient("Tariq H. Shah", 66, "Male", "MR-10058")
NADIA = patient("Nadia F. Iqbal", 34, "Female", "MR-10077")

CLAIMS = {
    "A_appendectomy_ready": {
        "title": "A. Emergency appendectomy, complete file",
        "form": {
            "patient_ref": "PT-1021", "panel": "Sehat Card", "submission_date": "2026-11-12",
            "emergency": True, "billed_amount": 165500,
        },
        "documents": {
            "discharge_summary": f"""DISCHARGE SUMMARY
{AHMED}
Date of Admission: 2026-11-02
Date of Discharge: 2026-11-04
Consultant: Dr. Omar Farooq

DISCHARGE DIAGNOSIS:
Acute appendicitis without perforation
ICD-10 Code: K35.80

PROCEDURE:
Emergency laparoscopic appendectomy on 2026-11-02

HOSPITAL COURSE:
He presented with 18 hours of right lower abdominal pain, nausea and fever.
Ultrasound abdomen showed an inflamed appendix of 9 mm.
He underwent laparoscopic appendectomy the same day without complications.
He tolerated oral diet on the first postoperative day.

DISCHARGE MEDICINES:
Tab Co-amoxiclav 625 mg three times daily for 5 days
Tab Paracetamol 500 mg as needed""",
            "itemized_bill": bill(AHMED, "INV-5521", "2026-11-04", [
                ("Room charges (2 days)", 16000), ("Operation theatre", 45000),
                ("Surgeon and anaesthesia fee", 62000), ("Medicines and disposables", 31500),
                ("Ultrasound and laboratory tests", 11000)]),
            "operative_note": f"""OPERATIVE NOTE
{AHMED}
Date of Surgery: 2026-11-02
Surgeon: Dr. Omar Farooq

PREOPERATIVE DIAGNOSIS: Acute appendicitis
POSTOPERATIVE DIAGNOSIS: Acute appendicitis without perforation
PROCEDURE PERFORMED: Laparoscopic appendectomy
ANAESTHESIA: General

FINDINGS: Inflamed, non-perforated appendix. No free pus.
DESCRIPTION: Three ports were placed. The mesoappendix was divided and the appendix
was removed in a bag. Blood loss was minimal. There were no complications.""",
            "ultrasound_report": f"""ULTRASOUND REPORT - ABDOMEN
{AHMED}
Date: 2026-11-02

FINDINGS: Non-compressible tubular structure in the right iliac fossa, 9 mm in diameter,
with surrounding fat stranding. Liver, gallbladder and kidneys are normal.
IMPRESSION: Findings are consistent with acute appendicitis.""",
            "emergency_note": f"""EMERGENCY DEPARTMENT NOTE
{AHMED}
Arrival: 2026-11-02 06:40

COMPLAINT: Severe right lower abdominal pain for 18 hours with vomiting.
EXAMINATION: Temperature 38.4 C, pulse 108. Rebound tenderness in the right iliac fossa.
DECISION: Surgical emergency. Admit for immediate appendectomy.""",
        },
    },
    "B_pneumonia_missing": {
        "title": "B. Pneumonia, 9-day stay, documents missing",
        "form": {
            "patient_ref": "PT-1034", "panel": "Corporate Panel", "submission_date": "2026-11-25",
            "emergency": False, "billed_amount": 138000,
        },
        "documents": {
            "discharge_summary": f"""DISCHARGE SUMMARY
{SARA}
Date of Admission: 2026-11-08
Date of Discharge: 2026-11-17
Consultant: Dr. Hina Aslam

DISCHARGE DIAGNOSIS:
Community acquired pneumonia, right lower lobe
Type 2 diabetes mellitus

HOSPITAL COURSE:
She was admitted with fever, productive cough and shortness of breath for four days.
Chest X-ray showed right lower lobe consolidation. CBC showed a raised white cell count.
She received intravenous ceftriaxone and oral azithromycin.
Her oxygen saturation was normal on room air at discharge.

DISCHARGE MEDICINES:
Tab Cefixime 400 mg once daily for 5 days
Tab Metformin 500 mg twice daily""",
            "itemized_bill": bill(SARA, "INV-5602", "2026-11-17", [
                ("Room charges (9 days)", 72000), ("Consultant visits", 27000),
                ("Medicines and oxygen", 28500), ("Laboratory and radiology", 10500)]),
            "cbc_report": f"""COMPLETE BLOOD COUNT (CBC) REPORT
{SARA}
Date: 2026-11-08

Haemoglobin          11.8 g/dL
White cell count     16.9 x10^9/L   (high)
Neutrophils          86 %           (high)
Platelets            310 x10^9/L""",
        },
    },
    "C_knee_no_preapproval": {
        "title": "C. Planned knee replacement, no pre-approval (scanned)",
        "scanned": ["operative_note"],
        "form": {
            "patient_ref": "PT-1058", "panel": "Corporate Panel", "submission_date": "2026-11-20",
            "emergency": False, "billed_amount": 575000,
        },
        "documents": {
            "discharge_summary": f"""DISCHARGE SUMMARY
{TARIQ}
Date of Admission: 2026-11-09
Date of Discharge: 2026-11-13
Consultant: Dr. Kamran Javed

DISCHARGE DIAGNOSIS:
Primary osteoarthritis of the right knee

PROCEDURE:
Elective right total knee replacement on 2026-11-10

HOSPITAL COURSE:
He had severe right knee pain for three years that did not improve with medicines
and physiotherapy. X-ray of the right knee showed loss of joint space.
Surgery was planned in the clinic. Recovery was smooth and he walked with a frame.""",
            "itemized_bill": bill(TARIQ, "INV-5633", "2026-11-13", [
                ("Room charges (4 days)", 48000), ("Operation theatre", 95000),
                ("Surgeon and anaesthesia fee", 140000), ("Knee implant", 245000),
                ("Medicines and physiotherapy", 47000)]),
            "operative_note": f"""OPERATIVE NOTE
{TARIQ}
Date of Surgery: 2026-11-10
Surgeon: Dr. Kamran Javed

PREOPERATIVE DIAGNOSIS: Osteoarthritis, right knee
POSTOPERATIVE DIAGNOSIS: Osteoarthritis, right knee
PROCEDURE PERFORMED: Right total knee replacement

FINDINGS: Severe loss of cartilage in the medial compartment with bone spurs.
DESCRIPTION: Cemented femoral and tibial components were placed. The knee was stable
with full extension. There were no complications.""",
            "orthopedic_note": f"""ORTHOPEDIC CONSULTATION NOTE
{TARIQ}
Date: 2026-10-21

He has severe right knee pain at rest and at night and can walk less than 100 metres.
Painkillers, injections and six months of physiotherapy have failed.
ADVICE: Right total knee replacement. This surgery is medically necessary.""",
            "xray_report": f"""X-RAY REPORT - RIGHT KNEE
{TARIQ}
Date: 2026-10-21

FINDINGS: Marked loss of medial joint space, osteophytes and subchondral sclerosis.
IMPRESSION: Severe osteoarthritis, Kellgren-Lawrence grade 4.""",
            "implant_invoice": f"""IMPLANT INVOICE
Supplier: Demo Ortho Supplies (fictional)    Invoice No: IMP-0912
Date: 2026-11-10
{TARIQ}

Cemented total knee system, right, size 5       PKR 245,000""",
        },
    },
    "E_dka_ready": {
        "title": "E. Diabetic ketoacidosis, longer stay with reason",
        "form": {
            "patient_ref": "PT-1077", "panel": "Sehat Card", "submission_date": "2026-11-28",
            "emergency": True, "billed_amount": 128000,
        },
        "documents": {
            "discharge_summary": f"""DISCHARGE SUMMARY
{NADIA}
Date of Admission: 2026-11-15
Date of Discharge: 2026-11-21
Consultant: Dr. Hina Aslam

DISCHARGE DIAGNOSIS:
Type 1 diabetes mellitus with diabetic ketoacidosis without coma
ICD-10 Code: E10.10

HOSPITAL COURSE:
She presented with vomiting, rapid breathing and blood sugar of 486 mg/dL.
She received intravenous fluids and an insulin infusion.
Stay was extended because recurrent ketosis required a second insulin infusion on day 4.
She was taught insulin injection technique before discharge.""",
            "itemized_bill": bill(NADIA, "INV-5680", "2026-11-21", [
                ("High dependency unit (2 days)", 50000), ("Room charges (4 days)", 32000),
                ("Medicines, insulin and fluids", 28000), ("Laboratory tests", 18000)]),
            "blood_sugar_report": f"""BLOOD SUGAR REPORT
{NADIA}
Date: 2026-11-15

Random blood glucose      486 mg/dL   (high)
Urine ketones             4+
HbA1c                     11.2 %      (high)""",
            "emergency_note": f"""EMERGENCY DEPARTMENT NOTE
{NADIA}
Arrival: 2026-11-15 22:10

COMPLAINT: Vomiting and rapid breathing for one day. Missed insulin doses.
EXAMINATION: Drowsy but responsive, dehydrated, pulse 122.
DECISION: Diabetic ketoacidosis. Admit to high dependency unit.""",
        },
    },
}


def make_pdf(text: str, scanned: bool) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((50, 40), LABEL, fontsize=8, color=(0.7, 0, 0))
    page.insert_text((50, 56), HOSPITAL, fontsize=9)
    # A fixed-width font keeps the bill columns aligned.
    page.insert_text((50, 84), text.split("\n"), fontsize=9, fontname="cour", lineheight=1.45)
    if not scanned:
        return pdf.tobytes(garbage=4, deflate=True, no_new_id=True)
    # Turn the page into a slightly rotated picture so it has no text layer.
    pixmap = page.get_pixmap(dpi=130, colorspace=pymupdf.csGRAY)
    scan = pymupdf.open()
    sheet = scan.new_page()
    sheet.draw_rect(sheet.rect, color=None, fill=(0.97, 0.97, 0.95))
    sheet.insert_image(sheet.rect + (8, 8, -8, -8), stream=pixmap.tobytes("jpeg", jpg_quality=55))
    return scan.tobytes(garbage=4, deflate=True, no_new_id=True)


def make_packs() -> None:
    if PACKS.exists():
        shutil.rmtree(PACKS)
    for name, pack in CLAIMS.items():
        folder = PACKS / name
        folder.mkdir(parents=True)
        info = {"title": pack["title"], **pack["form"]}
        (folder / "claim.json").write_text(
            json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        for kind, text in pack["documents"].items():
            is_scan = kind in pack.get("scanned", [])
            (folder / f"{kind}.pdf").write_bytes(make_pdf(text, is_scan))


def make_history(rows: int = 40) -> None:
    """Past claims: they feed the annual limit check and, later, the dashboard."""
    rng = random.Random(2026)
    policy = load_policy()
    procedures = policy["procedures"]
    common = ["missing_document", "no_preapproval", "late_submission", "stay_over_limit",
              "amount_over_limit", "diagnosis_mismatch"]
    with (ROOT / "data" / "claims_history.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["claim_id", "patient_ref", "procedure", "admission_date", "stay_days", "amount",
                      "status", "rejection_reason", "submitted_days_after_discharge"])
        for number in range(1, rows + 1):
            kind = rng.choice(list(procedures))
            rules = procedures[kind]
            reason = ""
            if rng.random() < 0.35:
                options = [r for r in common if r != "no_preapproval" or rules["is_surgery"]]
                reason = rng.choice(options)
            stay = rng.randint(min(1, rules["max_stay_days"]), rules["max_stay_days"])
            stay += rng.randint(1, 4) if reason == "stay_over_limit" else 0
            share = rng.uniform(1.05, 1.3) if reason == "amount_over_limit" else rng.uniform(0.6, 0.98)
            days = rng.randint(16, 30) if reason == "late_submission" else rng.randint(1, 14)
            out.writerow([
                f"SYN-{number:04}", f"PT-{rng.randint(2001, 2030)}", kind,
                date(2026, 1, 5) + timedelta(days=rng.randint(0, 280)), stay,
                int(round(rules["max_amount"] * share, -2)),
                "rejected" if reason else "paid", reason, days,
            ])


if __name__ == "__main__":
    make_packs()
    make_history()
    print(f"Wrote {len(CLAIMS)} claim packs and data/claims_history.csv")
