# UOL AI-Based Admission & Scholarship Guidance System

An AI-powered, SQLite-backed Streamlit guidance platform built exclusively from **official University of Lahore (UOL) sources** (`https://uol.edu.pk/`) for **Fall 2026 / 2026-2027**.

A student only needs to enter a **department name** (full name, abbreviation such as `CS`, `AI`, `SE`, `DPT`, `LBS`, `Pharm-D`, or even a misspelled query like `Artifical Inteligence` or `Compter Scince`), and the system automatically displays:

1. **Available Degree Programmes** (level, duration, semesters, class timings, HEC/council recognition)
2. **Admission Eligibility, Previous Education & Minimum Marks**
3. **Entry Test Requirements** (UOL Entry Test, Interview, HEC LAT, GAT/NTS where applicable)
4. **Merit, Sports & Need-Based Scholarships** (department-specific slabs + High Achievers BS policy + Sports + Need-Based Financial Assistance + UCMD exclusion rules)
5. **Semester-Wise Fees & Total Degree Cost** (with interactive chart and CSV download)
6. **Required Admission Documents** (general, undergraduate, postgraduate, and scholarship checklists)
7. **Complete Admission Procedure** (8-step online portal workflow and UOL Admissions Office contacts)

---

## Project Structure

```text
uol_admission_system/
├── .streamlit/
│   └── config.toml                 # UOL theme & headless server configuration
├── assets/
│   └── logo.png                    # University of Lahore branding asset
├── data/
│   ├── raw_pdfs/                   # Cached official UOL PDFs (Prospectus, Guides, Fees, FA Handbook)
│   ├── uol_departments.json        # 48 verified UOL departments & faculties
│   ├── uol_admission_criteria.json # 243 verified programme eligibility records
│   ├── uol_fees.csv                # 1,503 semester-by-semester fee rows
│   ├── uol_fee_totals.json         # 256 programme total degree cost schedules
│   ├── uol_scholarships.json       # Department merit slabs + university-wide policies
│   ├── uol_documents.json          # Required documents, 8-step process & office contacts
│   ├── missing_information_report.json
│   └── data_coverage_report.json
├── database/
│   └── uol_database.db             # Populated SQLite database (tables + 594 RAG chunks)
├── modules/
│   ├── web_scraper.py              # Official *.uol.edu.pk PDF downloader & scraper
│   ├── data_cleaning.py            # PDF/HTML parser & zero-fabrication dataset builder
│   ├── database_manager.py         # SQLite schema, loader & RAG chunk builder
│   ├── department_search.py        # Hybrid Alias + Fuzzy + TF-IDF spelling-tolerant search
│   └── rag_engine.py               # Grounded RAG retrieval + Groq LLM (with fallback)
├── tests/
│   └── test_system.py              # Automated unit, integration & Streamlit AppTest suite
├── app.py                          # Main Streamlit web application
├── requirements.txt
└── README.md
```

---

## Setup & Installation

### 1. Prerequisites
- Python **3.10+** (tested on Python 3.14.3)
- Optional: A `GROQ_API_KEY` set in environment variables, `.env`, or `../.env.txt` for LLM-synthesized RAG responses (if omitted or offline, the system automatically uses its deterministic verified database extract fallback).

### 2. Install Dependencies
```bash
cd uol_admission_system
pip install -r requirements.txt
```
> **Note:** On environments without optional `rapidfuzz`, `groq`, or `python-dotenv` wheels, `modules/department_search.py` and `modules/rag_engine.py` include pure-Python / `requests` fallbacks so the application still runs cleanly with `streamlit`, `pandas`, `scikit-learn`, `altair`, and `requests`.

### 3. Build / Refresh the SQLite Database
The application auto-initializes `database/uol_database.db` on first launch if missing. To rebuild it manually from the verified JSON/CSV datasets:
```bash
python -m modules.database_manager
```

### 4. Run the Application
```bash
streamlit run app.py
```
Then open the URL printed by Streamlit in your browser (typically `http://localhost:8501`).

---

## Running Tests

Run the full automated test suite (database integrity, fuzzy/spelling-corrected search, partial/unavailable department handling, RAG retrieval/answering, and Streamlit UI smoke tests):
```bash
python -m unittest discover -s tests -v
```

---

## Data Integrity & Official Sources

- **Source Restriction:** All datasets originate strictly from official `*.uol.edu.pk` webpages and official Fall 2026 / 2026-2027 PDFs (`https://uol.edu.pk/admissions/`, `https://uol.edu.pk/UOL-Prospectus-2026-27.pdf`, `https://uol.edu.pk/wp-content/uploads/2026/06/FA-handbook.pdf`, `https://uol.edu.pk/wp-content/uploads/2026/09/Scholarship-Flyer-2.pdf`, and department guides/fee PDFs).
- **Zero Fabrication Policy:** Missing or unpublished items (such as UCMD MBBS/BDS fee PDFs, International Qualifications Fall 2026 fee PDFs, or non-itemized sport-by-sport scholarship percentages) are never guessed and are explicitly labeled:
  `"Official information not available. Please contact the UOL Admission Office."`
