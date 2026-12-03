# AI/ML Hackathon 2026 Finalists
## Submission by Team 09
## Vivek Kadre 20269220
## Siddhanth Podugu 20269190

---

## Problem 1: Smart Department Document Management Hub
Build a clean, full-stack web application where staff can drop in raw scanned
PDFs or images, and the system automatically reads the text (OCR), sorts each document into
the right university category, extracts dates and names, connects related records and protects
sensitive records with strict role-based login, you are free to roam around and play with your
ideas.

---

## Core Specs
- **Backend:** Python, Flask, SQLite (with FTS5 full-text search)
- **ML Model:** LinearSVC (`services/classifier.joblib`), model was trained by us using keywords in the ocr scanned text.
- **Categories:** 14 document categories mapped to 4 visibility groups (`Faculty`, `Department`, `Students`, `Restricted`)
- **Confidence Threshold:** `< 0.35` automatically flagged as `needs review` (red); confident predictions highlighted in green
- **OCR & Extraction:** Local OCR (`services/ocr.py`) + automated extraction of dates, names, roll numbers, reference numbers, and amounts (`services/extractor.py`)
- **Upload Limits:** Max 20 files per batch, 20 MB per file (`PDF`, `PNG`, `JPG`, `JPEG`, `TIF`, `TIFF`, `WEBP`)
- **Deduplication:** SHA-256 file hashing prevents duplicate active uploads

## Key Features
- **Search & Filtering:** Full-text search across filenames, OCR text, roll numbers, reference numbers, categories, groups, and date ranges
- **Admin Uploader Filter:** Dropdown to view all files uploaded by a specific user
- **Role-Based Access Control (5 Tiers):** `Admin`, `Faculty`, `Staff`, `Viewer`, `Student` (students only view their own allowed records matched by roll number)
- **Versioning & Audit Trail:** Retains full document version history; logs uploads, OCR runs, edits, deletions, and password changes (exportable to CSV)
- **Security:** Arithmetic CAPTCHA on login, hashed passwords, Admin-only user creation and password reset
- **UI:** Responsive layout with persistent Light/Dark mode toggle
- **Deployment:** Hosted on custom domain behind Cloudflare (DDoS protection + SSL/TLS). It is publically accessible at https://records.vivekkadre.com

## Quick Start
```bash
pip install -r requirements.txt
python app.py

