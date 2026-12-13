"""Patient updates in English, Roman Urdu and Urdu. Fixed templates, no AI, no patient name."""

from urllib.parse import quote

from claimshield.schemas import MISSING_REASONS, PolicyResult

LANGUAGES = ("English", "Roman Urdu", "Urdu")

TEMPLATES = {
    "checking": (
        "Your claim is being checked by the hospital. Claim No: {no}.",
        "Aap ka claim hospital mein check ho raha hai. Claim No: {no}.",
        "ہسپتال میں آپ کے کلیم کی جانچ ہو رہی ہے۔ کلیم نمبر: {no}",
    ),
    "missing": (
        "Your claim {no} needs: {items}. Please contact the billing counter.",
        "Aap ke claim {no} ke liye yeh chahiye: {items}. "
        "Baraye meharbani billing counter se rabta karein.",
        "آپ کے کلیم نمبر {no} کے لیے یہ درکار ہے: {items}۔ براہِ مہربانی بلنگ کاؤنٹر سے رابطہ کریں۔",
    ),
    "submitted": (
        "Your claim has been submitted. Claim No: {no}.",
        "Aap ka claim submit ho gaya hai. Claim No: {no}.",
        "آپ کا کلیم جمع ہو گیا ہے۔ کلیم نمبر: {no}",
    ),
    "rejected": (
        "The panel has rejected your claim {no}. "
        "The hospital is reviewing it. Please contact the billing counter.",
        "Panel ne aap ka claim {no} reject kar diya hai. Hospital is ka jaiza le raha hai. "
        "Baraye meharbani billing counter se rabta karein.",
        "پینل نے آپ کا کلیم نمبر {no} مسترد کر دیا ہے۔ ہسپتال اس کا جائزہ لے رہا ہے۔ "
        "براہِ مہربانی بلنگ کاؤنٹر سے رابطہ کریں۔",
    ),
    "appealed": (
        "The hospital has appealed the decision on your claim {no}. We will update you.",
        "Hospital ne aap ke claim {no} ke faislay par appeal kar di hai. Hum aap ko batayenge.",
        "ہسپتال نے آپ کے کلیم نمبر {no} کے فیصلے پر اپیل کر دی ہے۔ ہم آپ کو آگاہ کریں گے۔",
    ),
    "paid": (
        "Your claim {no} has been approved and paid by the panel.",
        "Panel ne aap ka claim {no} manzoor kar ke ada kar diya hai.",
        "پینل نے آپ کا کلیم نمبر {no} منظور کر کے ادا کر دیا ہے۔",
    ),
}


def patient_message(status: str, claim_no: str, policy: PolicyResult) -> dict[str, str]:
    """The update for the claim's current status, by language."""
    missing = [
        item for f in policy.blocking if f.reason_key in MISSING_REASONS for item in f.items
    ]
    key = status if status in TEMPLATES else "missing" if missing else "checking"
    items = list(dict.fromkeys(missing))
    values = {"no": claim_no, "items": ", ".join(items)}
    # Isolation marks keep English words and numbers in the right place in right-to-left text.
    isolated = {"no": f"\u2068{claim_no}\u2069", "items": "، ".join(f"\u2068{i}\u2069" for i in items)}
    english, roman, urdu = TEMPLATES[key]
    return dict(zip(LANGUAGES, (
        english.format(**values), roman.format(**values), urdu.format(**isolated)
    )))


def whatsapp_link(text: str) -> str:
    """Opens WhatsApp with the text filled in. Staff choose the contact and press send."""
    return f"https://wa.me/?text={quote(text, safe='')}"
