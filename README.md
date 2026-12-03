# Smart Department Document Hub

A local hackathon prototype covering upload, OCR, extraction, classification,
SQLite persistence, search, CSV export, preview, version history, roles and audit logs.

## Dataset inspection findings

The supplied ZIP contains 500 scanned, single-page PDF files. PDFs have no
embedded text, so OCR is required. Filenames follow `DOC-<record>-<code>.pdf`.
The suffix codes 01–15 correspond to 15 recurring document templates. The
challenge brief mentions 14 categories, so confirm the official category list
with organizers before final submission. This starter currently supports all
15 observed dataset types.

## Setup on macOS

```bash
brew install tesseract
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

Initial login:
- username: `admin`
- password: `ChangeMe123!`

Create a different admin password immediately. Set a strong random `SECRET_KEY`
environment variable before use.

## Train classifier on the supplied mixed dataset

Extract `dataset.zip` to a folder, then run:

```bash
python train_classifier.py /path/to/dataset
```

The training script uses the two-digit suffix as the dataset label, OCRs
labelled PDFs, trains TF-IDF + LinearSVC, prints held-out metrics, and saves
`services/classifier.joblib`. New uploaded documents are classified from OCR
text; their filenames are not used as labels.

## Current limitations to understand before the live demo

- Dataset-derived categories are 15 observed document templates; confirm
  whether organizers expect 14 broader categories.
- The trained LinearSVC confidence is a rough normalized decision score,
  not a calibrated probability. Treat it as a review signal, not certainty.
- Regex metadata extraction is heuristic and OCR can misread fields.
- Date search currently expects ISO dates in stored metadata; raw OCR text
  search can still locate alternate date spellings.
- This is a hackathon/local prototype, not a production security system.
  Audit rows are append-only through the app but SQLite admins can alter them.
- For deployment, add CSRF protection, rate limiting, malware scanning,
  robust file signature validation, encrypted backups, secure secret handling,
  stricter role-to-record ownership rules, and database-level audit protections.
- The default Student policy only exposes Internship, Scholarship and BTech
  Project records matching the student's extracted roll number. Check the
  actual institutional policy with organizers.

## Notes

Uploaded files are stored under `uploads/`; SQLite data is in
`department_hub.db`. Back up both together.
