"""
SQLite Database Manager for UOL AI-Based Admission & Scholarship Guidance System.

Populates database/uol_database.db from verified datasets in data/ and provides
fast read queries and RAG chunk retrieval for the frontend and AI engine.
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "database", "uol_database.db")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_and_populate_db(
    data_dir: str = DEFAULT_DATA_DIR,
    db_path: str = DEFAULT_DB_PATH,
) -> Dict[str, int]:
    """Create schema and load all verified JSON/CSV datasets into SQLite."""
    with open(os.path.join(data_dir, "uol_departments.json"), encoding="utf-8") as f:
        departments = json.load(f)
    with open(os.path.join(data_dir, "uol_admission_criteria.json"), encoding="utf-8") as f:
        admission_criteria = json.load(f)
    with open(os.path.join(data_dir, "uol_fee_totals.json"), encoding="utf-8") as f:
        fee_totals = json.load(f)
    with open(os.path.join(data_dir, "uol_scholarships.json"), encoding="utf-8") as f:
        scholarships = json.load(f)
    with open(os.path.join(data_dir, "uol_documents.json"), encoding="utf-8") as f:
        documents = json.load(f)
    with open(os.path.join(data_dir, "data_coverage_report.json"), encoding="utf-8") as f:
        coverage = json.load(f)
    with open(os.path.join(data_dir, "missing_information_report.json"), encoding="utf-8") as f:
        missing_info = json.load(f)

    with open(os.path.join(data_dir, "uol_fees.csv"), encoding="utf-8", newline="") as f:
        semester_fees = list(csv.DictReader(f))

    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS departments;
        DROP TABLE IF EXISTS admission_criteria;
        DROP TABLE IF EXISTS fee_totals;
        DROP TABLE IF EXISTS semester_fees;
        DROP TABLE IF EXISTS merit_scholarships;
        DROP TABLE IF EXISTS global_policies;
        DROP TABLE IF EXISTS rag_chunks;

        CREATE TABLE departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT UNIQUE NOT NULL,
            short_name TEXT,
            faculty_name TEXT NOT NULL,
            official_url TEXT,
            admission_pdf_url TEXT,
            fee_pdf_url TEXT,
            programs_offered_json TEXT,
            programs_count INTEGER,
            has_admission_criteria INTEGER,
            has_fee_structure INTEGER,
            has_merit_scholarship INTEGER,
            scholarship_exclusion_note TEXT,
            session TEXT,
            last_verified TEXT,
            availability_status TEXT
        );

        CREATE TABLE admission_criteria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT NOT NULL,
            faculty_name TEXT,
            program_name TEXT NOT NULL,
            degree_level TEXT,
            duration TEXT,
            total_semesters TEXT,
            required_previous_qualification TEXT,
            eligible_study_groups_json TEXT,
            minimum_marks_or_percentage TEXT,
            minimum_percentage_value TEXT,
            entry_test_requirement TEXT,
            eligibility_raw TEXT,
            recognized_by TEXT,
            class_timings TEXT,
            specialization TEXT,
            matched_fee_program TEXT,
            source_url TEXT,
            document_title TEXT,
            session TEXT,
            last_verified TEXT,
            availability_status TEXT
        );

        CREATE TABLE fee_totals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT NOT NULL,
            faculty_name TEXT,
            program_name TEXT NOT NULL,
            currency TEXT,
            regular_semesters_count INTEGER,
            has_summer_semester INTEGER,
            registration_fee_once TEXT,
            admission_fee TEXT,
            total_semesters_fee TEXT,
            total_degree_cost TEXT,
            source_url TEXT,
            document_title TEXT,
            session TEXT,
            last_verified TEXT,
            availability_status TEXT
        );

        CREATE TABLE semester_fees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT NOT NULL,
            faculty_name TEXT,
            program_name TEXT NOT NULL,
            currency TEXT,
            semester_label TEXT,
            semester_order INTEGER,
            is_summer INTEGER,
            is_optional INTEGER,
            courses TEXT,
            credit_hours TEXT,
            tuition_per_cr_hr TEXT,
            tuition_fee TEXT,
            enrollment_fee TEXT,
            examination_fee TEXT,
            medical_diagnostic_charges TEXT,
            societies_club_fee TEXT,
            lab_studies_fee TEXT,
            other_charges TEXT,
            total_semester_fee TEXT,
            source_url TEXT,
            document_title TEXT,
            session TEXT,
            last_verified TEXT,
            availability_status TEXT
        );

        CREATE TABLE merit_scholarships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT NOT NULL,
            programs_covered TEXT,
            slabs_json TEXT,
            note TEXT,
            pg_note TEXT,
            source_url TEXT,
            secondary_source_url TEXT
        );

        CREATE TABLE global_policies (
            policy_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL
        );

        CREATE TABLE rag_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_name TEXT,
            chunk_type TEXT,
            title TEXT,
            content TEXT NOT NULL,
            source_url TEXT,
            session TEXT,
            last_verified TEXT
        );

        CREATE INDEX idx_adm_dept ON admission_criteria(department_name);
        CREATE INDEX idx_fee_tot_dept ON fee_totals(department_name);
        CREATE INDEX idx_sem_fee_dept ON semester_fees(department_name);
        CREATE INDEX idx_merit_dept ON merit_scholarships(department_name);
        CREATE INDEX idx_rag_dept ON rag_chunks(department_name);
        """
    )

    for d in departments:
        cur.execute(
            """
            INSERT INTO departments (
                department_name, short_name, faculty_name, official_url,
                admission_pdf_url, fee_pdf_url, programs_offered_json,
                programs_count, has_admission_criteria, has_fee_structure,
                has_merit_scholarship, scholarship_exclusion_note,
                session, last_verified, availability_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["department_name"],
                d.get("short_name", ""),
                d["faculty_name"],
                d.get("official_url", ""),
                d.get("admission_pdf_url", ""),
                d.get("fee_pdf_url", ""),
                json.dumps(d.get("programs_offered", []), ensure_ascii=False),
                int(d.get("programs_count", 0)),
                1 if d.get("has_admission_criteria") else 0,
                1 if d.get("has_fee_structure") else 0,
                1 if d.get("has_merit_scholarship") else 0,
                d.get("scholarship_exclusion_note", ""),
                d.get("session", ""),
                d.get("last_verified", ""),
                d.get("availability_status", ""),
            ),
        )

    for a in admission_criteria:
        cur.execute(
            """
            INSERT INTO admission_criteria (
                department_name, faculty_name, program_name, degree_level,
                duration, total_semesters, required_previous_qualification,
                eligible_study_groups_json, minimum_marks_or_percentage,
                minimum_percentage_value, entry_test_requirement,
                eligibility_raw, recognized_by, class_timings,
                specialization, matched_fee_program, source_url,
                document_title, session, last_verified, availability_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                a["department_name"],
                a.get("faculty_name", ""),
                a["program_name"],
                a.get("degree_level", ""),
                a.get("duration", ""),
                str(a.get("total_semesters", "")),
                a.get("required_previous_qualification", ""),
                json.dumps(a.get("eligible_study_groups", []), ensure_ascii=False),
                a.get("minimum_marks_or_percentage", ""),
                a.get("minimum_percentage_value", ""),
                a.get("entry_test_requirement", ""),
                a.get("eligibility_raw", ""),
                a.get("recognized_by", ""),
                a.get("class_timings", ""),
                a.get("specialization", ""),
                a.get("matched_fee_program", ""),
                a.get("source_url", ""),
                a.get("document_title", ""),
                a.get("session", ""),
                a.get("last_verified", ""),
                a.get("availability_status", ""),
            ),
        )

    for ft in fee_totals:
        cur.execute(
            """
            INSERT INTO fee_totals (
                department_name, faculty_name, program_name, currency,
                regular_semesters_count, has_summer_semester,
                registration_fee_once, admission_fee,
                total_semesters_fee, total_degree_cost,
                source_url, document_title, session, last_verified, availability_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ft["department_name"],
                ft.get("faculty_name", ""),
                ft["program_name"],
                ft.get("currency", "PKR"),
                int(ft.get("regular_semesters_count", 0)),
                1 if ft.get("has_summer_semester") else 0,
                str(ft.get("registration_fee_once", "")),
                str(ft.get("admission_fee", "")),
                str(ft.get("total_semesters_fee", "")),
                str(ft.get("total_degree_cost", "")),
                ft.get("source_url", ""),
                ft.get("document_title", ""),
                ft.get("session", ""),
                ft.get("last_verified", ""),
                ft.get("availability_status", ""),
            ),
        )

    for sf in semester_fees:
        cur.execute(
            """
            INSERT INTO semester_fees (
                department_name, faculty_name, program_name, currency,
                semester_label, semester_order, is_summer, is_optional,
                courses, credit_hours, tuition_per_cr_hr, tuition_fee,
                enrollment_fee, examination_fee, medical_diagnostic_charges,
                societies_club_fee, lab_studies_fee, other_charges,
                total_semester_fee, source_url, document_title, session,
                last_verified, availability_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sf["department_name"],
                sf.get("faculty_name", ""),
                sf["program_name"],
                sf.get("currency", "PKR"),
                sf.get("semester_label", ""),
                int(sf.get("semester_order", 0)),
                1 if str(sf.get("is_summer", "")).lower() == "true" else 0,
                1 if str(sf.get("is_optional", "")).lower() == "true" else 0,
                sf.get("courses", ""),
                sf.get("credit_hours", ""),
                sf.get("tuition_per_cr_hr", ""),
                sf.get("tuition_fee", ""),
                sf.get("enrollment_fee", ""),
                sf.get("examination_fee", ""),
                sf.get("medical_diagnostic_charges", "0"),
                sf.get("societies_club_fee", "0"),
                sf.get("lab_studies_fee", "0"),
                sf.get("other_charges", "0"),
                sf.get("total_semester_fee", ""),
                sf.get("source_url", ""),
                sf.get("document_title", ""),
                sf.get("session", ""),
                sf.get("last_verified", ""),
                sf.get("availability_status", ""),
            ),
        )

    for block in scholarships.get("merit_by_department", []):
        for dname in block.get("departments", []):
            cur.execute(
                """
                INSERT INTO merit_scholarships (
                    department_name, programs_covered, slabs_json,
                    note, pg_note, source_url, secondary_source_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dname,
                    block.get("programs_covered", ""),
                    json.dumps(block.get("slabs", []), ensure_ascii=False),
                    block.get("note", ""),
                    block.get("pg_note", ""),
                    block.get("source_url", ""),
                    block.get("secondary_source_url", ""),
                ),
            )

    policies_to_store = {
        "university_wide_policies": scholarships.get("university_wide_policies", {}),
        "scholarships_metadata": scholarships.get("metadata", {}),
        "documents_and_procedure": documents,
        "coverage_report": coverage,
        "missing_information_report": missing_info,
    }
    for k, payload in policies_to_store.items():
        cur.execute(
            "INSERT INTO global_policies (policy_key, payload_json) VALUES (?, ?)",
            (k, json.dumps(payload, ensure_ascii=False)),
        )

    # Build RAG chunks for every department and university-wide policies
    rag_rows = _build_rag_chunks(
        departments, admission_criteria, fee_totals, semester_fees, scholarships, documents
    )
    cur.executemany(
        """
        INSERT INTO rag_chunks (
            department_name, chunk_type, title, content, source_url, session, last_verified
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rag_rows,
    )

    conn.commit()
    counts = {
        "departments": len(departments),
        "admission_criteria": len(admission_criteria),
        "fee_totals": len(fee_totals),
        "semester_fees": len(semester_fees),
        "rag_chunks": len(rag_rows),
    }
    conn.close()
    return counts


def _build_rag_chunks(
    departments, admission_criteria, fee_totals, semester_fees, scholarships, documents
) -> List[tuple]:
    chunks: List[tuple] = []

    adm_by_dept: Dict[str, List[Dict]] = {}
    for a in admission_criteria:
        adm_by_dept.setdefault(a["department_name"], []).append(a)

    tot_by_dept: Dict[str, List[Dict]] = {}
    for ft in fee_totals:
        tot_by_dept.setdefault(ft["department_name"], []).append(ft)

    sem_by_dept_prog: Dict[tuple, List[Dict]] = {}
    for sf in semester_fees:
        sem_by_dept_prog.setdefault((sf["department_name"], sf["program_name"]), []).append(sf)

    merit_by_dept: Dict[str, Dict] = {}
    for block in scholarships.get("merit_by_department", []):
        for d in block.get("departments", []):
            merit_by_dept[d] = block

    for d in departments:
        dn = d["department_name"]
        # 1. Overview chunk
        progs_str = "; ".join(d.get("programs_offered", []))
        overview_text = (
            f"Department: {dn} ({d.get('short_name', '')})\n"
            f"Faculty: {d['faculty_name']}\n"
            f"Official Website: {d.get('official_url', '')}\n"
            f"Programs Offered ({d.get('programs_count', 0)}): {progs_str}\n"
            f"Availability Status: {d.get('availability_status', '')}"
        )
        chunks.append((dn, "overview", f"{dn} Overview", overview_text, d.get("official_url", ""), d.get("session", ""), d.get("last_verified", "")))

        # 2. Admission criteria chunk per program
        for a in adm_by_dept.get(dn, []):
            txt = (
                f"Department: {dn} | Program: {a['program_name']} ({a.get('degree_level', '')})\n"
                f"Duration: {a.get('duration', '')} | Semesters: {a.get('total_semesters', '')}\n"
                f"Previous Qualification: {a.get('required_previous_qualification', '')}\n"
                f"Eligible Study Groups: {', '.join(a.get('eligible_study_groups', []))}\n"
                f"Minimum Marks/CGPA: {a.get('minimum_marks_or_percentage', '')}\n"
                f"Entry Test: {a.get('entry_test_requirement', '')}\n"
                f"Recognized By: {a.get('recognized_by', '')} | Timings: {a.get('class_timings', '')}\n"
                f"Official Eligibility Details: {a.get('eligibility_raw', '')}"
            )
            chunks.append((dn, "admission_criteria", f"{dn} - {a['program_name']} Eligibility", txt, a.get("source_url", ""), a.get("session", ""), a.get("last_verified", "")))

        # 3. Fee chunks per program
        for ft in tot_by_dept.get(dn, []):
            curr = ft.get("currency", "PKR")
            sems = sem_by_dept_prog.get((dn, ft["program_name"]), [])
            sem_lines = [
                f"  - {s['semester_label']}: Tuition={s['tuition_fee']} {curr}, Enrollment={s['enrollment_fee']}, Exam={s['examination_fee']}, Other={s['other_charges']}, Total={s['total_semester_fee']} {curr}"
                for s in sems
            ]
            txt = (
                f"Department: {dn} | Fee Schedule for {ft['program_name']} ({curr})\n"
                f"Registration Fee (Payable Once): {ft['registration_fee_once']} {curr}\n"
                f"Total Semesters Fee: {ft['total_semesters_fee']} {curr}\n"
                f"Total Degree Cost: {ft['total_degree_cost']} {curr}\n"
                + "\n".join(sem_lines)
            )
            chunks.append((dn, "fee_structure", f"{dn} - {ft['program_name']} Fees", txt, ft.get("source_url", ""), ft.get("session", ""), ft.get("last_verified", "")))

        # 4. Merit scholarship chunk
        if dn in merit_by_dept:
            mb = merit_by_dept[dn]
            slabs_txt = "; ".join(f"{s['marks_range']}: {s['scholarship_percentage']}" for s in mb.get("slabs", []))
            txt = (
                f"Merit Scholarship for {dn} ({mb.get('programs_covered', '')}):\n"
                f"Slabs: {slabs_txt}\n"
                f"Notes: {mb.get('note', '')} {mb.get('pg_note', '')}"
            )
            chunks.append((dn, "merit_scholarship", f"{dn} Merit Scholarship", txt, mb.get("source_url", ""), "Fall 2026 / 2026-2027", d.get("last_verified", "")))

    # 5. University-wide policy chunks (GLOBAL)
    uwp = scholarships.get("university_wide_policies", {})
    for key in ("merit_scholarship_general_rules", "sports_scholarship", "need_based_scholarship"):
        if key in uwp:
            pol = uwp[key]
            chunks.append((
                "UNIVERSITY_WIDE",
                key,
                key.replace("_", " ").title(),
                json.dumps(pol, ensure_ascii=False, indent=2),
                pol.get("source_url", ""),
                pol.get("session", ""),
                pol.get("last_verified", ""),
            ))

    chunks.append((
        "UNIVERSITY_WIDE",
        "documents_and_procedure",
        "UOL Required Admission Documents & Application Procedure",
        json.dumps(documents, ensure_ascii=False, indent=2),
        "https://uol.edu.pk/admissions/",
        documents.get("session", ""),
        documents.get("last_verified", ""),
    ))

    return chunks


def get_all_departments(db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("SELECT * FROM departments ORDER BY faculty_name, department_name").fetchall()
    conn.close()
    res = []
    for r in rows:
        d = dict(r)
        d["programs_offered"] = json.loads(d.pop("programs_offered_json") or "[]")
        res.append(d)
    return res


def get_department_bundle(department_name: str, db_path: str = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    dept_row = conn.execute(
        "SELECT * FROM departments WHERE department_name = ?", (department_name,)
    ).fetchone()
    if not dept_row:
        conn.close()
        return None

    dept = dict(dept_row)
    dept["programs_offered"] = json.loads(dept.pop("programs_offered_json") or "[]")

    adm_rows = conn.execute(
        "SELECT * FROM admission_criteria WHERE department_name = ? ORDER BY id", (department_name,)
    ).fetchall()
    admission_list = []
    for r in adm_rows:
        item = dict(r)
        item["eligible_study_groups"] = json.loads(item.pop("eligible_study_groups_json") or "[]")
        admission_list.append(item)

    fee_tot_rows = conn.execute(
        "SELECT * FROM fee_totals WHERE department_name = ? ORDER BY id", (department_name,)
    ).fetchall()
    fee_totals = [dict(r) for r in fee_tot_rows]

    sem_rows = conn.execute(
        "SELECT * FROM semester_fees WHERE department_name = ? ORDER BY id, semester_order", (department_name,)
    ).fetchall()
    semester_fees = [dict(r) for r in sem_rows]

    merit_row = conn.execute(
        "SELECT * FROM merit_scholarships WHERE department_name = ?", (department_name,)
    ).fetchone()
    merit_scholarship = None
    if merit_row:
        merit_scholarship = dict(merit_row)
        merit_scholarship["slabs"] = json.loads(merit_scholarship.pop("slabs_json") or "[]")

    pol_rows = conn.execute("SELECT policy_key, payload_json FROM global_policies").fetchall()
    global_policies = {r["policy_key"]: json.loads(r["payload_json"]) for r in pol_rows}

    conn.close()
    return {
        "department": dept,
        "admission_criteria": admission_list,
        "fee_totals": fee_totals,
        "semester_fees": semester_fees,
        "merit_scholarship": merit_scholarship,
        "global_policies": global_policies,
    }


def get_rag_chunks_for_department(department_name: str, db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        "SELECT * FROM rag_chunks WHERE department_name = ? OR department_name = 'UNIVERSITY_WIDE'",
        (department_name,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_global_policy(policy_key: str, db_path: str = DEFAULT_DB_PATH) -> Any:
    conn = get_connection(db_path)
    row = conn.execute(
        "SELECT payload_json FROM global_policies WHERE policy_key = ?", (policy_key,)
    ).fetchone()
    conn.close()
    return json.loads(row["payload_json"]) if row else None


if __name__ == "__main__":
    counts = init_and_populate_db()
    print("SQLite DB populated successfully:", counts)
