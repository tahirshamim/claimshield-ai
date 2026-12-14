# Test log

## Final test on 5 unseen reports (14 Dec 2026, live AI)

The MTSamples reports in `data/samples/holdout/` were set aside before development and were first
run in this test. Each is a single report without a bill, so missing documents are expected.

| Report | Category found | ICD-10 suggestion | Result | Correct? |
|---|---|---|---|---|
| 1. Perforated appendicitis | Appendectomy | K35.80, unspecified appendicitis | Missing documents, High risk | Code missed the perforation. Fixed, see below |
| 2. Gangrenous cholecystitis | Cholecystectomy | K82.A1, gangrene of gallbladder | Missing documents, High risk | Yes |
| 3. Delivery after fetal death | Normal delivery | O36.4XX0, maternal care for intrauterine death | Missing documents, code flagged as not matching | Yes. The sample policy does not list this code for a delivery, so staff must decide |
| 4. Eyelid surgery | None | H02.30, blepharochalasis | Cosmetic surgery, excluded | Yes |
| 5. Pneumonia with COPD | Pneumonia | J44.1, COPD exacerbation | Missing documents, code flagged as not matching | Wrongly called an OPD visit. Fixed, see below |

- No report caused a crash or an AI error. One report took 17 to 49 seconds.
- The AI found 36 facts. All 36 evidence quotes were found in the source text.

### Problems found and fixed

1. **Complication ignored in the ICD code.** A stated complication must now be in the chosen code when
   a code with it exists. Report 1 then gave K35.201 (with perforation) at 80% confidence. That code
   also says generalized peritonitis, while the report says only "signs of peritonitis", so staff
   must confirm it.
2. **Admitted patient treated as an OPD visit.** The rule now also looks for words such as "has been
   admitted". Report 5 is no longer excluded.

After these fixes, reports 1 and 5 no longer count as unseen. All development samples were run again.

## Live app test by Abdullah Agha (14 Dec 2026)

Done by hand on https://claimshield-ai.streamlit.app/, as reported by the tester.

| Step | Expected | Result |
|---|---|---|
| Check sample A | Ready to submit | OK |
| Check sample B | Chest X-ray missing, High risk | OK |
| Check a phone photo sample | The photo is read and a result is shown | OK |
| Write the appeal letter | The citations match the documents | OK |

## Other checks

| Check | Result |
|---|---|
| Automated tests (`pytest -q`) | 240 passed |
| Text read from 3 phone photos with Gemini | 1,150 of 1,150 words |
| Text read from the same photos with the backup OCR | 97.5%, 15.6% and 99.7% of words |
| AI rate limit reached during testing | The app showed "not checked" and did not guess |
| Appeal letter for the rejected knee claim | Every citation matched the document line |

## Known limits

- The backup OCR can miss most of a dark or tilted photo. The app warns staff to check the text.
- Free AI limits can delay checks when several people use the app at once.
- The app is tested on synthetic and anonymized reports only, not on real hospital claims.
