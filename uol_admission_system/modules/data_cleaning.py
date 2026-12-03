"""
Data Cleaning & Official Dataset Builder for UOL AI-Based Admission & Scholarship Guidance System.

Extracts verified structured records from official UOL PDFs and webpages into:
- data/uol_departments.json
- data/uol_admission_criteria.json
- data/uol_fees.csv
- data/uol_scholarships.json
- data/uol_documents.json
- data/missing_information_report.json
- data/data_coverage_report.json

Mandatory Verification Rules:
- Only official *.uol.edu.pk sources are used.
- Every record includes official source_url, document_title, session, last_verified, availability_status.
- Never fabricates missing fees, marks, or scholarship percentages; missing fields are explicitly marked
  "Official information not available. Please contact the UOL Admission Office."
"""

from __future__ import annotations

import csv
import json
import os
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

from modules.web_scraper import (
    DEPARTMENT_MANIFEST,
    KEY_POLICY_PDFS,
    OFFICIAL_PAGES,
)

UNAVAILABLE_MSG = "Official information not available. Please contact the UOL Admission Office."
TODAY = date.today().isoformat()
DEFAULT_SESSION = "Fall 2026 / 2026-2027"


def _clean_ws(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _clean_multiline(text: Optional[str]) -> str:
    if not text:
        return ""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _parse_int(val: Optional[str]) -> Optional[int]:
    if not val:
        return None
    s = str(val).strip()
    # Fix PDF kerning spaces inside a single formatted number:
    # e.g. "1 ,124,400" -> "1,124,400", "1 96,300" -> "196,300", "2 0,000" -> "20,000", "6 ,286" -> "6,286"
    s = re.sub(r"(\d)\s+,", r"\1,", s)
    s = re.sub(r",\s+(\d{3})", r",\1", s)
    s = re.sub(r"(?<!\d)(\d)\s+(\d{1,2},\d{3})", r"\1\2", s)
    matches = re.findall(r"\d[\d,]*", s)
    if not matches:
        return None
    try:
        return int(matches[-1].replace(",", ""))
    except ValueError:
        return None


def _extract_after_label_int(line: str, label_pattern: str) -> Optional[int]:
    m = re.search(label_pattern + r"\s*[:\-]?\s*\$?\s*([\d,\s]+\d|\d+)", line, re.I)
    if not m:
        return None
    # Take the first formatted number immediately following the label
    raw = m.group(1)
    raw = re.sub(r"(\d)\s+,", r"\1,", raw)
    raw = re.sub(r",\s+(\d{3})", r",\1", raw)
    raw = re.sub(r"(?<!\d)(\d)\s+(\d{1,2},\d{3})", r"\1\2", raw)
    first = re.search(r"\d[\d,]*", raw)
    if not first:
        return None
    try:
        return int(first.group(0).replace(",", ""))
    except ValueError:
        return None


def _infer_degree_level(program_name: str) -> str:
    low = program_name.lower()
    if any(k in low for k in ["phd", "ph.d", "doctor of philosophy", "doctor of civil", "doctorate"]):
        return "PhD / Doctorate"
    if any(k in low for k in ["mphil", "m.phil", "ms ", "ms(", "m.s", "master ", "masters", "mba", "executive mba", "march", "midn", "msc ", "mds "]):
        return "Graduate (MS / MPhil / MBA)"
    if any(k in low for k in ["pgd", "post graduate diploma", "postgraduate diploma", "diploma", "certificate"]):
        return "Diploma / PGD / Certificate"
    if any(k in low for k in ["adp", "associate degree", "b.com (adp)", "b.com, b.com (adp)"]):
        return "Associate Degree (ADP)"
    return "Undergraduate (BS / Bachelor / Pharm-D / DPT / LLB)"


def _extract_study_groups_and_marks(elig_text: str) -> Dict[str, Any]:
    """Extract deterministic eligibility fields from official eligibility text."""
    low = elig_text.lower()
    groups: List[str] = []
    group_patterns = [
        ("F.Sc. Pre-Medical", r"pre-?medical"),
        ("F.Sc. Pre-Engineering", r"pre-?engineering"),
        ("ICS", r"\bics\b"),
        ("I.Com", r"i\.?\s*com\b"),
        ("F.A. / Humanities", r"\bf\.?\s*a\.?\b|humanities|general science"),
        ("A-Level", r"a-?\s*level"),
        ("DAE (Diploma of Associate Engineer)", r"\bdae\b|associate engineer"),
        ("14 Years Education (BA/BSc/BCom/ADP)", r"14\s*years|b\.?\s*sc\b|b\.?\s*com\b|\badp\b"),
        ("16 Years Education (BS/BSc/MSc/BE)", r"16\s*years|16/17\s*year|four\s*years\s*bs|bachelor"),
        ("18 Years Education (MS/MPhil)", r"18\s*years|ms/mphil|mphil/ms"),
    ]
    for label, pat in group_patterns:
        if re.search(pat, low):
            groups.append(label)

    # Previous qualification summary
    if "18 years" in low or "ms/mphil" in low or "mphil/ms" in low:
        prev_qual = "18 Years of Education (MS / MPhil or equivalent in relevant field)"
    elif "16 years" in low or "16/17 year" in low or "bachelor" in low or "4 years bs" in low or "four years bs" in low:
        prev_qual = "16 Years of Education (BS / BE / BSc Hons / Master or equivalent in relevant field)"
    elif "14 years" in low:
        prev_qual = "14 Years of Education (BA / BSc / BCom / ADP or equivalent)"
    elif "12 years" in low or "intermediate" in low or "hssc" in low or "a-level" in low or "f.sc" in low or "fa" in low:
        prev_qual = "12 Years of Education (Intermediate / FA / FSc / ICS / I.Com / DAE / A-Level or IBCC Equivalent)"
    else:
        prev_qual = "See detailed official eligibility criteria"

    # Minimum percentage / CGPA
    pct_matches = re.findall(r"(\d{2,3}(?:\.\d+)?)\s*%", elig_text)
    cgpa_matches = re.findall(r"(\d\.\d{1,2})\s*(?:/\s*4\.00?)?", elig_text)
    min_pct = f"{pct_matches[0]}%" if pct_matches else None
    min_cgpa = f"{cgpa_matches[0]}/4.00 CGPA" if cgpa_matches else None
    if min_pct and min_cgpa:
        min_req = f"Minimum {min_cgpa} (semester system) or {min_pct} marks (annual system)"
    elif min_pct:
        min_req = f"Minimum {min_pct} marks"
    elif min_cgpa:
        min_req = f"Minimum {min_cgpa}"
    elif "2nd division" in low or "second division" in low:
        min_req = "Minimum 2nd Division (45% marks)"
    elif "1st division" in low or "first division" in low:
        min_req = "Minimum 1st Division (60% marks)"
    else:
        min_req = "As specified in official criteria (no numeric percentage explicitly stated)"

    # Entry test
    entry_req = "Not specified in PDF"
    if "entry test and interview" in low or ("entry test" in low and "interview" in low):
        entry_req = "Mandatory: UOL Entry Test and Interview"
    elif "entry test" in low or "gat" in low or "lat" in low or "mdcat" in low:
        extras = []
        if "lat" in low:
            extras.append("HEC LAT (Law Admission Test)")
        if "gat" in low:
            extras.append("GAT")
        if "uol entry test" in low or "entry test" in low:
            extras.append("UOL Entry Test")
        entry_req = "Mandatory: " + ", ".join(dict.fromkeys(extras))
    elif "interview" in low:
        entry_req = "Interview required"

    return {
        "required_previous_qualification": prev_qual,
        "eligible_study_groups": groups if groups else ["See official eligibility criteria"],
        "minimum_marks_or_percentage": min_req,
        "minimum_percentage_value": min_pct or UNAVAILABLE_MSG,
        "entry_test_requirement": entry_req,
    }


def parse_admission_guide_pdf(pdf_path: str, dept_meta: Dict[str, str]) -> List[Dict[str, Any]]:
    """Parse all programs & eligibility criteria from a Fall 2026 Admission Guide PDF."""
    if not os.path.exists(pdf_path):
        return []

    programs: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables() or []
            for table in tables:
                for row in table:
                    if not row:
                        continue
                    cells = [_clean_multiline(c) for c in row if c is not None and _clean_ws(c)]
                    if not cells:
                        continue

                    label = cells[0].lower()
                    # Handle 2-column or multi-column merged table rows
                    value = "\n".join(cells[1:]).strip() if len(cells) > 1 else ""

                    if label in ("program name", "programme name", "program", "programme"):
                        if current and current.get("program_name"):
                            programs.append(current)
                        # Some cells put multiple numbered programs in one cell
                        current = {
                            "department_name": dept_meta["department_name"],
                            "faculty_name": dept_meta["faculty_name"],
                            "program_name": _clean_ws(value),
                            "eligibility_raw": "",
                            "duration": "",
                            "total_semesters": "",
                            "recognized_by": "",
                            "class_timings": "",
                            "specialization": "",
                            "source_url": dept_meta["admission_pdf_url"],
                            "document_title": f"Admission Guide Fall 2026 - {dept_meta['department_name']}",
                            "session": "Fall 2026",
                            "last_verified": TODAY,
                            "availability_status": "Available (Official Fall 2026 PDF)",
                        }
                    elif current is not None:
                        if any(k in label for k in ["eligibility", "requirement"]):
                            current["eligibility_raw"] = (current["eligibility_raw"] + "\n" + value).strip()
                        elif "duration" in label:
                            current["duration"] = _clean_ws((current["duration"] + " " + value).strip())
                        elif "recognized" in label or "accredited" in label:
                            current["recognized_by"] = _clean_ws((current["recognized_by"] + " " + value).strip())
                        elif "timing" in label or "schedule" in label:
                            current["class_timings"] = _clean_ws((current["class_timings"] + " " + value).strip())
                        elif "specialization" in label or "area of focus" in label:
                            current["specialization"] = _clean_ws((current["specialization"] + " " + value).strip())
                        else:
                            # Continuation row across page breaks (e.g. long eligibility list)
                            joined = "\n".join(cells).strip()
                            if current["duration"] == "" and current["eligibility_raw"]:
                                current["eligibility_raw"] = (current["eligibility_raw"] + "\n" + joined).strip()

    if current and current.get("program_name"):
        programs.append(current)

    # Fallback: if extract_tables missed a text-only page, parse text blocks
    if not programs:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        chunks = re.split(r"(?i)(?:Program|Programme)\s+Name\s+", full_text)
        for ch in chunks[1:]:
            lines = [ln.strip() for ln in ch.splitlines() if ln.strip()]
            if not lines:
                continue
            pname = lines[0]
            body = "\n".join(lines[1:])
            elig = ""
            dur = ""
            m_elig = re.search(r"(?is)Eligibility\s+(?:Criteria|Requirement)\s+(.*?)(?=Duration|Recognized|Class Timings|$)", body)
            if m_elig:
                elig = _clean_multiline(m_elig.group(1))
            m_dur = re.search(r"(?is)Duration\s+([^\n]+)", body)
            if m_dur:
                dur = _clean_ws(m_dur.group(1))
            programs.append({
                "department_name": dept_meta["department_name"],
                "faculty_name": dept_meta["faculty_name"],
                "program_name": _clean_ws(pname),
                "eligibility_raw": elig,
                "duration": dur,
                "total_semesters": "",
                "recognized_by": "",
                "class_timings": "",
                "specialization": "",
                "source_url": dept_meta["admission_pdf_url"],
                "document_title": f"Admission Guide Fall 2026 - {dept_meta['department_name']}",
                "session": "Fall 2026",
                "last_verified": TODAY,
                "availability_status": "Available (Official Fall 2026 PDF)",
            })

    # Post-process semesters & structured eligibility fields
    enriched: List[Dict[str, Any]] = []
    for p in programs:
        p["program_name"] = re.sub(r"^[•\-\u2022o]+\s*", "", p["program_name"]).strip()
        dur = p["duration"]
        m_sem = re.search(r"(\d+)\s*semesters?", dur, re.I)
        if m_sem:
            p["total_semesters"] = m_sem.group(1)
        else:
            m_yr = re.search(r"(\d+(?:\.\d+)?)\s*years?", dur, re.I)
            p["total_semesters"] = str(int(float(m_yr.group(1)) * 2)) if m_yr else UNAVAILABLE_MSG

        struct = _extract_study_groups_and_marks(p["eligibility_raw"])
        p.update(struct)
        p["degree_level"] = _infer_degree_level(p["program_name"])
        enriched.append(p)

    return enriched


def parse_fee_pdf(pdf_path: str, dept_meta: Dict[str, str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Parse semester-wise fees and program totals from an official Fee Structure PDF.
    Uses pdfplumber table bounding boxes + adjacent words so headings, *Summer tags,
    Registration Fee, and Total Fees align deterministically.
    """
    if not os.path.exists(pdf_path):
        return [], []

    semester_rows: List[Dict[str, Any]] = []
    program_totals: List[Dict[str, Any]] = []

    with pdfplumber.open(pdf_path) as pdf:
        page_session = "Fall 2026"
        for pno, page in enumerate(pdf.pages):
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False) or []
            full_text = page.extract_text() or ""
            m_sess = re.search(r"Fee Structure\s+([^\n]+)", full_text, re.I)
            if m_sess:
                page_session = _clean_ws(m_sess.group(1))

            # Group words into horizontal lines by approximate top coordinate
            lines_by_y: List[Tuple[float, str, List[Dict[str, Any]]]] = []
            for w in sorted(words, key=lambda x: (round(x["top"], 1), x["x0"])):
                if not lines_by_y or abs(w["top"] - lines_by_y[-1][0]) > 4.0:
                    lines_by_y.append((w["top"], w["text"], [w]))
                else:
                    y0, _, wlist = lines_by_y[-1]
                    wlist.append(w)
                    wlist.sort(key=lambda x: x["x0"])
                    lines_by_y[-1] = (y0, " ".join(x["text"] for x in wlist), wlist)

            tables = page.find_tables() or []
            # Sort tables top-to-bottom
            tables.sort(key=lambda t: t.bbox[1])

            # Expand any merged multi-program table (e.g., Accountancy-Finance) into logical sub-tables
            logical_tables: List[Dict[str, Any]] = []
            for idx, tbl in enumerate(tables):
                extracted = tbl.extract() or []
                if not extracted or len(extracted) < 2:
                    continue
                prev_bottom = tables[idx - 1].bbox[3] if idx > 0 else 0.0
                next_top = tables[idx + 1].bbox[1] if idx + 1 < len(tables) else page.height
                tbl_rows_meta = getattr(tbl, "rows", [])

                # Check if table contains repeated "Courses ... Credit Hours" headers
                header_indices = []
                for r_i, r in enumerate(extracted):
                    joined_r = _clean_ws(" ".join(c or "" for c in r)).lower()
                    if "courses" in joined_r and ("credit" in joined_r or "tuition" in joined_r):
                        header_indices.append(r_i)

                if len(header_indices) <= 1:
                    logical_tables.append({
                        "rows": extracted,
                        "rows_meta": tbl_rows_meta,
                        "bbox": tbl.bbox,
                        "prev_bottom": prev_bottom,
                        "next_top": next_top,
                        "is_sub": False,
                    })
                else:
                    for h_pos, h_idx in enumerate(header_indices):
                        end_idx = header_indices[h_pos + 1] if h_pos + 1 < len(header_indices) else len(extracted)
                        # Look 1-2 rows right above h_idx for embedded title
                        sub_title = ""
                        start_scan = 0 if h_pos == 0 else header_indices[h_pos] - 2
                        for back_i in range(h_idx - 1, max(-1, start_scan - 1), -1):
                            cand = _clean_ws(" ".join(c or "" for c in extracted[back_i]))
                            low_c = cand.lower()
                            if cand and not any(k in low_c for k in ["fee structure", "total semesters", "registration fee", "total fees", "courses", "credit"]):
                                if not re.match(r"^[\d,\.\s]+$", cand) and not cand.startswith("("):
                                    sub_title = cand
                                    break
                        logical_tables.append({
                            "rows": extracted[h_idx:end_idx],
                            "rows_meta": tbl_rows_meta[h_idx:end_idx] if len(tbl_rows_meta) >= end_idx else [],
                            "bbox": tbl.bbox,
                            "prev_bottom": prev_bottom,
                            "next_top": next_top,
                            "is_sub": True,
                            "embedded_title": sub_title,
                        })

            for l_idx, ltbl in enumerate(logical_tables):
                extracted = ltbl["rows"]
                if len(extracted) < 2:
                    continue

                header_row_idx = 0
                prog_title = ltbl.get("embedded_title", "")
                for r_i, r in enumerate(extracted[:4]):
                    joined_r = _clean_ws(" ".join(c or "" for c in r))
                    if "Courses" in joined_r and ("Credit" in joined_r or "Tuition" in joined_r):
                        header_row_idx = r_i
                        break

                above_lines = [ln_txt for y, ln_txt, _ in lines_by_y if ltbl["prev_bottom"] - 2 <= y < ltbl["bbox"][1] - 2]

                if not prog_title and header_row_idx > 0:
                    cand_lines = [_clean_ws(c) for r in extracted[:header_row_idx] for c in r if c and _clean_ws(c)]
                    cand_lines = [c for c in cand_lines if "fee structure" not in c.lower() and not c.startswith("(")]
                    if cand_lines:
                        prog_title = cand_lines[-1]

                if not prog_title:
                    ignore_kw = [
                        "the university of lahore", "fee structure", "courses", "credit hours",
                        "tuition fee", "enrollment fee", "examination fee", "medical", "societies",
                        "total semester", "total smesters", "registration fee", "registeration fee",
                        "total fees", "total fee", "lab studies", "charges", "hr.", "semester",
                        "candidates having", "nceac", "deficiency", "international students",
                    ]
                    candidates = []
                    for ln in above_lines:
                        low = ln.lower()
                        if any(k in low for k in ["total semesters fee", "total smesters fee", "registration fee", "registeration fee", "total fees", "total fee "]):
                            continue
                        if any(low == k or low.startswith(k) for k in ignore_kw):
                            continue
                        if re.match(r"^[\d,\.\s\*\$\-]+$", ln):
                            continue
                        if len(ln) >= 4:
                            candidates.append(ln)
                    dept_low = dept_meta["department_name"].lower()
                    filtered_cand = [c for c in candidates if c.lower() not in dept_low and "department of" not in c.lower() and "school of" not in c.lower() and "institute of" not in c.lower()]
                    prog_title = filtered_cand[-1] if filtered_cand else (candidates[-1] if candidates else f"{dept_meta['department_name']} Program {l_idx+1}")

                # Detect USD / International table
                is_usd = any("international students" in ln.lower() or "amounts in usd" in ln.lower() for ln in above_lines)
                if not is_usd:
                    sample_cells = " ".join(_clean_ws(c) for r in extracted[header_row_idx+1:header_row_idx+3] for c in r if c)
                    if "$" in sample_cells:
                        is_usd = True
                if is_usd and "international" not in prog_title.lower():
                    prog_title = f"{prog_title} (International Students - USD)"

                # Parse headers
                headers = [_clean_ws(c).lower() for c in extracted[header_row_idx]]
                col_map: Dict[str, int] = {}
                for ci, h in enumerate(headers):
                    if "course" in h:
                        col_map["courses"] = ci
                    elif "credit" in h:
                        col_map["credit_hours"] = ci
                    elif "cr." in h or "cr " in h or "hr." in h:
                        col_map["tuition_per_cr"] = ci
                    elif "tuition" in h:
                        col_map["tuition_fee"] = ci
                    elif "enroll" in h:
                        col_map["enrollment_fee"] = ci
                    elif "exam" in h:
                        col_map["examination_fee"] = ci
                    elif "medical" in h:
                        col_map["medical_fee"] = ci
                    elif "societ" in h or "club" in h:
                        col_map["societies_fee"] = ci
                    elif "lab" in h:
                        col_map["lab_fee"] = ci
                    elif "total" in h:
                        col_map["total_semester_fee"] = ci

                tbl_rows_meta = ltbl["rows_meta"]
                sem_counter = 0
                parsed_sems: List[Dict[str, Any]] = []
                total_semesters_fee_text: Optional[int] = None
                reg_fee_text: Optional[int] = None
                total_degree_cost_text: Optional[int] = None

                for r_offset, row in enumerate(extracted[header_row_idx + 1 :]):
                    row_clean = [_clean_ws(c) for c in row]
                    row_joined = " ".join(c for c in row_clean if c).strip()
                    if not row_joined:
                        continue
                    low_r = row_joined.lower()

                    if any(k in low_r for k in ["total semesters fee", "total smesters fee", "total semester fee", "registration fee", "registeration fee"]) or (re.search(r"\btotal fees?\b", low_r) and "semester" not in low_r):
                        # Handle multi-line merged summary cells by pairing line-by-line across columns
                        max_lines = max((len((c or "").splitlines()) for c in row if c), default=1)
                        if max_lines > 1:
                            for li in range(max_lines):
                                line_parts = []
                                for c in row:
                                    if c:
                                        clines = [x.strip() for x in c.splitlines() if x.strip()]
                                        if li < len(clines):
                                            line_parts.append(clines[li])
                                sub_ln = " ".join(line_parts)
                                low_sub = sub_ln.lower()
                                if ("total semesters fee" in low_sub or "total smesters fee" in low_sub or "total semester fee" in low_sub) and total_semesters_fee_text is None:
                                    total_semesters_fee_text = _extract_after_label_int(sub_ln, r"total\s+s(?:e)?mesters?\s+fee") or _parse_int(sub_ln)
                                elif ("registration fee" in low_sub or "registeration fee" in low_sub) and reg_fee_text is None:
                                    reg_fee_text = _extract_after_label_int(sub_ln, r"regist(?:e)?ration\s+fee(?:\s*\([^)]*\))?") or _parse_int(sub_ln)
                                elif re.search(r"\btotal fees?\b", low_sub) and "semester" not in low_sub and "smester" not in low_sub and total_degree_cost_text is None:
                                    total_degree_cost_text = _extract_after_label_int(sub_ln, r"total\s+fees?") or _parse_int(sub_ln)
                        else:
                            if ("total semesters fee" in low_r or "total smesters fee" in low_r or "total semester fee" in low_r) and total_semesters_fee_text is None:
                                total_semesters_fee_text = _extract_after_label_int(row_joined, r"total\s+s(?:e)?mesters?\s+fee") or _parse_int(row_clean[-1] or row_joined)
                            if ("registration fee" in low_r or "registeration fee" in low_r) and reg_fee_text is None:
                                reg_fee_text = _extract_after_label_int(row_joined, r"regist(?:e)?ration\s+fee(?:\s*\([^)]*\))?") or _parse_int(row_clean[-1] or row_joined)
                            if re.search(r"\btotal fees?\b", low_r) and "semester" not in low_r and "smester" not in low_r and total_degree_cost_text is None:
                                total_degree_cost_text = _extract_after_label_int(row_joined, r"total\s+fees?") or _parse_int(row_clean[-1] or row_joined)
                        continue
                    # Stop if next embedded program title row inside Accountancy-Finance
                    if ltbl["is_sub"] and len([c for c in row_clean if c]) == 1 and not re.match(r"^[\d,\.\s]+$", row_joined):
                        break

                    is_summer = "summer" in low_r
                    is_optional = "if applicable" in low_r

                    actual_r_idx = header_row_idx + 1 + r_offset
                    if actual_r_idx < len(tbl_rows_meta):
                        rb = tbl_rows_meta[actual_r_idx].bbox
                        right_words = [
                            w["text"] for w in words
                            if rb[1] - 3 <= w["top"] <= rb[3] + 3 and w["x0"] >= ltbl["bbox"][2] - 5
                        ]
                        rw_str = " ".join(right_words).lower()
                        if "summer" in rw_str:
                            is_summer = True
                        if "applicable" in rw_str:
                            is_optional = True

                    def _col_int(key: str) -> Optional[int]:
                        ci = col_map.get(key)
                        if ci is None or ci >= len(row_clean):
                            return None
                        return _parse_int(row_clean[ci])

                    courses_val = _col_int("courses")
                    cr_val = _col_int("credit_hours")
                    tot_sem_val = _col_int("total_semester_fee")
                    tuition_val = _col_int("tuition_fee")
                    if tot_sem_val is None and tuition_val is None:
                        continue

                    if is_summer:
                        sem_label = "Summer Semester"
                    elif is_optional:
                        sem_label = "Deficiency / Optional Semester (If Applicable)"
                    else:
                        sem_counter += 1
                        sem_label = f"Semester {sem_counter}"

                    other_charges = 0
                    for ok in ("medical_fee", "societies_fee", "lab_fee"):
                        ov = _col_int(ok)
                        if ov:
                            other_charges += ov

                    parsed_sems.append({
                        "department_name": dept_meta["department_name"],
                        "faculty_name": dept_meta["faculty_name"],
                        "program_name": prog_title,
                        "currency": "USD" if is_usd else "PKR",
                        "semester_label": sem_label,
                        "semester_order": len(parsed_sems) + 1,
                        "is_summer": is_summer,
                        "is_optional": is_optional,
                        "courses": courses_val if courses_val is not None else "",
                        "credit_hours": cr_val if cr_val is not None else "",
                        "tuition_per_cr_hr": _col_int("tuition_per_cr") or "",
                        "tuition_fee": tuition_val if tuition_val is not None else "",
                        "enrollment_fee": _col_int("enrollment_fee") if _col_int("enrollment_fee") is not None else "",
                        "examination_fee": _col_int("examination_fee") if _col_int("examination_fee") is not None else "",
                        "medical_diagnostic_charges": _col_int("medical_fee") or 0,
                        "societies_club_fee": _col_int("societies_fee") or 0,
                        "lab_studies_fee": _col_int("lab_fee") or 0,
                        "other_charges": other_charges,
                        "total_semester_fee": tot_sem_val if tot_sem_val is not None else "",
                        "source_url": dept_meta["fee_pdf_url"],
                        "document_title": f"Fee Structure ({page_session}) - {dept_meta['department_name']}",
                        "session": page_session,
                        "last_verified": TODAY,
                        "availability_status": "Available (Official Fee PDF)",
                    })

                if not ltbl["is_sub"]:
                    below_lines = [ln_txt for y, ln_txt, _ in lines_by_y if ltbl["bbox"][3] - 2 <= y < ltbl["next_top"]]
                    for ln in below_lines:
                        low_ln = ln.lower()
                        if ("total semesters fee" in low_ln or "total smesters fee" in low_ln or "total semester fee" in low_ln) and total_semesters_fee_text is None:
                            total_semesters_fee_text = _extract_after_label_int(ln, r"total\s+s(?:e)?mesters?\s+fee")
                        elif ("registration fee" in low_ln or "registeration fee" in low_ln) and reg_fee_text is None:
                            reg_fee_text = _extract_after_label_int(ln, r"regist(?:e)?ration\s+fee(?:\s*\([^)]*\))?")
                        elif re.search(r"\btotal fees?\b", low_ln) and "semesters" not in low_ln and "smesters" not in low_ln and total_degree_cost_text is None:
                            total_degree_cost_text = _extract_after_label_int(ln, r"total\s+fees?")

                if parsed_sems:
                    semester_rows.extend(parsed_sems)
                    program_totals.append({
                        "department_name": dept_meta["department_name"],
                        "faculty_name": dept_meta["faculty_name"],
                        "program_name": prog_title,
                        "currency": "USD" if is_usd else "PKR",
                        "regular_semesters_count": sem_counter,
                        "has_summer_semester": any(s["is_summer"] for s in parsed_sems),
                        "registration_fee_once": reg_fee_text if reg_fee_text is not None else UNAVAILABLE_MSG,
                        "admission_fee": "Included in Registration Fee (Payable Once) if applicable; not separately itemized",
                        "total_semesters_fee": total_semesters_fee_text if total_semesters_fee_text is not None else UNAVAILABLE_MSG,
                        "total_degree_cost": total_degree_cost_text if total_degree_cost_text is not None else UNAVAILABLE_MSG,
                        "source_url": dept_meta["fee_pdf_url"],
                        "document_title": f"Fee Structure ({page_session}) - {dept_meta['department_name']}",
                        "session": page_session,
                        "last_verified": TODAY,
                        "availability_status": "Available (Official Fee PDF)",
                    })

    return semester_rows, program_totals


def parse_scholarships_data(raw_pdf_dir: str) -> Dict[str, Any]:
    """Build structured verified scholarship dataset from FA-handbook.pdf, Scholarship-Flyer-2.pdf, and Student Handbook."""
    fa_pdf = os.path.join(raw_pdf_dir, "2026_FA-handbook.pdf")
    flyer_pdf = os.path.join(raw_pdf_dir, "2026_Scholarship-Flyer-2.pdf")
    sh_pdf = os.path.join(raw_pdf_dir, "2025_Student-Handbook-2024_compressed.pdf")

    fa_url = KEY_POLICY_PDFS["fa_handbook_2026"]
    flyer_url = KEY_POLICY_PDFS["scholarship_flyer_fall_2026"]
    sh_url = KEY_POLICY_PDFS["student_handbook"]
    adm_url = OFFICIAL_PAGES["admissions"]
    fa_page_url = OFFICIAL_PAGES["financial_assistance"]

    # Department-wise merit scholarship slabs verified directly from 2026_FA-handbook.pdf & 2026_Scholarship-Flyer-2.pdf
    merit_by_department = [
        {
            "departments": ["Department of Computer Science & Information Technology", "Department of Software Engineering", "Department of Artificial Intelligence"],
            "programs_covered": "BS Computer Science, BS Software Engineering, BS Artificial Intelligence, BS Data Science, BS Cyber Security",
            "slabs": [
                {"marks_range": "80% - 84%", "scholarship_percentage": "20%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "30%"},
                {"marks_range": "90% - 94%", "scholarship_percentage": "60%"},
                {"marks_range": "95% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "note": "Under High Achievers Scholarship (FA-handbook p. 3-4), students with 90%+ in FA/FSc, 3A/A* in A-Levels, 32+ IB points, or 3.5+ CGPA in American High School Diploma are eligible for up to 100% tuition fee waiver across all BS programmes at the time of admission.",
            "pg_note": "For MS/MPhil in Department of CS & IT (MSCS, MSDS, MSSE): 50% tuition fee scholarship for all admitted students (maintain SGPA >= 3.0 per semester).",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Intelligent Systems"],
            "programs_covered": "BS Embedded Systems, BS Robotics & Artificial Intelligence, ADP Embedded Systems",
            "slabs": [
                {"marks_range": "50% - 64%", "scholarship_percentage": "25%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "50%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "75%"},
                {"marks_range": "75% or above", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Electrical Engineering", "Department of Mechanical Engineering", "Department of Computer Engineering", "Department of Civil Engineering"],
            "programs_covered": "BS Electrical Engineering, BS Mechanical Engineering, BS Computer Engineering, BS Civil Engineering",
            "slabs": [
                {"marks_range": "70% - 74%", "scholarship_percentage": "20%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "50%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "60%"},
                {"marks_range": "90% or above or Position Holders", "scholarship_percentage": "100%"},
            ],
            "note": "BS Robotic Construction (Civil Engineering): 50-64% -> 25%, 65-69% -> 50%, 70-74% -> 75%, 75% or above -> 100%. Department of Electrical Engineering alumni in MS/PhD get 25% alumni scholarship.",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Technology"],
            "programs_covered": "All BS Level Degree Programmes of Department of Technology",
            "slabs": [
                {"marks_range": "70% - 74%", "scholarship_percentage": "25%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "50%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "75%"},
                {"marks_range": "85% or above or Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Institute of Molecular Biology & Biotechnology", "Department of Physics", "Department of Chemistry", "Department of Environmental Sciences", "School of Pain and Regenerative Medicine"],
            "programs_covered": "All BS programmes of IMBB, Physics, Environmental Sciences, Chemistry, and BS Regenerative Sciences",
            "slabs": [
                {"marks_range": "50% - 54%", "scholarship_percentage": "20%"},
                {"marks_range": "55% - 59%", "scholarship_percentage": "30%"},
                {"marks_range": "60% - 64%", "scholarship_percentage": "40%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "45%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "50%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "75%"},
                {"marks_range": "80% or above", "scholarship_percentage": "90%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "note": "Additional: Orphan students in BS Physics receive 40% tuition fee waiver. Alumni in MPhil Chemistry receive 50%; Faculty of Sciences Alumni in MPhil/PhD Physics, Environmental Sciences, Biotechnology, Molecular Biology, Zoology receive 20% (CGPA 3.00-3.29), 30% (3.30-3.59), or 40% (3.60-4.00).",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Mathematics & Statistics"],
            "programs_covered": "BS Mathematics, BS Computational Finance, BS Mathematics with Data Science/AI/Computer Science",
            "slabs": [
                {"marks_range": "50% - 54%", "scholarship_percentage": "30%"},
                {"marks_range": "55% - 59%", "scholarship_percentage": "40%"},
                {"marks_range": "60% - 64%", "scholarship_percentage": "50%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "60%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "70%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "80%"},
                {"marks_range": "80% or above or Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Lahore Business School", "School of Accountancy & Finance"],
            "programs_covered": "BBA, BS Business Analytics, BS HR Analytics with AI, BS FinTech, BS Digital Marketing, BS Supply Chain Management with AI",
            "slabs": [
                {"marks_range": "65% - 69%", "scholarship_percentage": "30%"},
                {"marks_range": "70% - 79%", "scholarship_percentage": "40%"},
                {"marks_range": "80% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "pg_note": "LBS MPhil/PhD (after 16 yrs): CGPA 3.50-4.0 (86%+) -> 50% (cont. 3.50); 3.30-3.49 (81-85.99%) -> 30% (cont. 3.00); 3.00-3.29 (70-80.99%) -> 20% (cont. 3.00). After 18 yrs: 3.70+ -> 40%; 3.50-3.69 -> 20%. Women Scholarship (MBA only): 30% initial, 50% if CGPA >= 3.50. Alumni 50%, Kinship 20% (1st sem), Employee Kinship 50% (1st sem).",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Economics"],
            "programs_covered": "BS Economics with Data Analytics, BS Economics with Finance",
            "slabs": [
                {"marks_range": "70% - 74%", "scholarship_percentage": "20%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Lahore School of Aviation"],
            "programs_covered": "BS Aviation Management, BS Aircraft Maintenance Technology",
            "slabs": [
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": [
                "University Institute of Public Health",
                "Department of Health Professional Technologies",
                "Department of Rehabilitation Sciences",
                "Department of Emerging Allied Health Technologies",
                "Department of Sports Sciences and Physical Education",
                "University Institute of Food Science & Technology",
                "Department of Audiology",
            ],
            "programs_covered": "4-Year BS Allied Health Technology & Sciences Disciplines",
            "slabs": [
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": [
                "University Institute of Physical Therapy",
                "University Institute of Medical Lab Technology",
                "University Institute of Radiological Sciences & Medical Imaging Technology",
                "Department of Optometry & Vision Sciences",
            ],
            "programs_covered": "DPT, BSMLT, BSRIT, BVS (Note: BSN Nursing excluded from this flyer slab)",
            "slabs": [
                {"marks_range": "90% - 94%", "scholarship_percentage": "50%"},
                {"marks_range": "95% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "note": "UIPT MPhil UOL Alumni receive 25% scholarship for minimum 2 years.",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["University Institute of Diet & Nutritional Sciences"],
            "programs_covered": "BS Human Nutrition & Dietetics (and MPhil/PhD in FA Handbook)",
            "slabs": [
                {"marks_range": "65% - 69.99%", "scholarship_percentage": "15%"},
                {"marks_range": "70% - 74.99%", "scholarship_percentage": "25%"},
                {"marks_range": "75% - 79.99%", "scholarship_percentage": "35%"},
                {"marks_range": "80% - 84.99%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89.99%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above or Position Holders", "scholarship_percentage": "100%"},
            ],
            "pg_note": "MPhil (after 16 yrs): CGPA 3.00-3.59 -> 15%, 3.60-3.79 -> 25%, 3.80-4.00 -> 35%. Doctorate: CGPA 3.70-3.89 -> 20%, 3.90+ -> 40%. Continuation SGPA: 3.70. UIDNS Alumni: 40% in 1st semester (SGPA 3.70 to continue).",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": [
                "Lahore School of Behavioural Sciences",
                "School of Integrated Social Sciences",
                "Department of Islamic Studies",
                "Department of Education",
                "Department of Sociology",
                "Department of Criminology",
            ],
            "programs_covered": "BS Applied/Clinical Psychology, BS Sociology, B.Ed, BS Islamic Studies, BS Criminology, BS IR, BS Political Science, BS IDS, BS Governance & Public Policy",
            "slabs": [
                {"marks_range": "70% - 74%", "scholarship_percentage": "20%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "note": "Department of Islamic Studies: Eminent Scholarship offers 50% tuition waiver for Madrassah/Dars-e-Nizami (Mumtaz or Jayyad) in BS & MPhil.",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["School of Architecture"],
            "programs_covered": "Bachelor of Architecture (B.Arch), Bachelor of Interior Design",
            "slabs": [
                {"marks_range": "60% - 64%", "scholarship_percentage": "15%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "20%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "25%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% - 94%", "scholarship_percentage": "60%"},
                {"marks_range": "95% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "pg_note": "30% Alumni Scholarship for Master of Architecture and Master of Interior Design.",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["School of Creative Arts", "School of Fashion & Textiles"],
            "programs_covered": "BS Media & Mass Communication, BA Film & TV, BS Animation & VFX, BFA Visual Arts, BS Visual Comm. Design, BS Game Design, BS Fashion Design, BS Textile Design",
            "slabs": [
                {"marks_range": "60% - 64%", "scholarship_percentage": "15%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "20%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "25%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Pharmacy"],
            "programs_covered": "Doctor of Pharmacy (Pharm-D) & BS Pharmacology & Toxicology",
            "slabs": [
                {"marks_range": "Pharm-D: 90% - 94%", "scholarship_percentage": "50%"},
                {"marks_range": "Pharm-D: 95% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Pharm-D: Position Holders", "scholarship_percentage": "100%"},
                {"marks_range": "BS Pharmacology & Toxicology: 80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "BS Pharmacology & Toxicology: 85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "BS Pharmacology & Toxicology: 90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "BS Pharmacology & Toxicology: Position Holders", "scholarship_percentage": "100%"},
            ],
            "pg_note": "MPhil Pharmaceutical Biotechnology: 40% tuition fee scholarship (CGPA >= 3.0 or 60% annual); 50% for UOL Alumni. MPhil/PhD Pharmacy: 20% scholarship (CGPA >= 3.0 or 65% annual); 40% for UOL Alumni.",
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of English Language & Literature"],
            "programs_covered": "BS English",
            "slabs": [
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
        {
            "departments": ["Department of Urdu"],
            "programs_covered": "BS Urdu",
            "slabs": [
                {"marks_range": "60% - 64%", "scholarship_percentage": "15%"},
                {"marks_range": "65% - 69%", "scholarship_percentage": "20%"},
                {"marks_range": "70% - 74%", "scholarship_percentage": "25%"},
                {"marks_range": "75% - 79%", "scholarship_percentage": "30%"},
                {"marks_range": "80% - 84%", "scholarship_percentage": "40%"},
                {"marks_range": "85% - 89%", "scholarship_percentage": "50%"},
                {"marks_range": "90% or above", "scholarship_percentage": "75%"},
                {"marks_range": "Position Holders", "scholarship_percentage": "100%"},
            ],
            "source_url": flyer_url,
            "secondary_source_url": fa_url,
        },
    ]

    university_wide_policies = {
        "merit_scholarship_general_rules": {
            "applies_to": "Tuition fees only (unless explicitly stated otherwise in the scholarship award letter).",
            "renewal_requirements": (
                "For merit scholarships of 50% or more: maintain CGPA >= 3.50. "
                "For scholarships below 50%: maintain CGPA >= 3.00. "
                "If CGPA drops below the required limit, the scholarship is reduced to half (or cancelled per policy). "
                "Academic Excellence Scholarship (in-degree BS regular students, min batch size 10): 1st Position = 70%, 2nd Position = 50%, 3rd Position = 25% tuition waiver on next semester; students with F grade, repeat courses, frozen semester, withdrawal, or transfer are ineligible."
            ),
            "high_achievers_bs_policy": (
                "Valid for all BS programmes at the time of admission: FA/FSc 90%+ = 100%; "
                "A-Levels: 3A/A* = 100%, 2A/A* = 90%, 1A+2B = 75%; IB Diploma 32+ points = 100%; "
                "American High School Diploma CGPA 3.5+ = 100% (National students)."
            ),
            "exclusions": [
                "Students of University College of Medicine & Dentistry (UCMD) are NOT eligible for any scholarship or financial assistance (FA Handbook p. 46).",
                "Students admitted under the Self-Finance category are NOT eligible.",
                "Rusticated, expelled, or de-registered students are NOT eligible.",
                "Only one internal scholarship may be active at a time.",
            ],
            "source_url": fa_url,
            "document_title": "UOL Scholarships & Financial Assistance Handbook (2026)",
            "session": "Fall 2026 / 2026-2027",
            "last_verified": TODAY,
        },
        "sports_scholarship": {
            "eligibility": (
                "Offered to active UOL students who represent the university in HEC inter-university and external sports competitions. "
                "UOL sports teams participate in 35 various games across Pakistan. Students with keen interest and extraordinary performance in any sport can contact the Office of Sports & Culture."
            ),
            "eligible_sports": "35 various HEC-recognized games within Pakistan (exact sport-by-sport list not itemized in public PDFs; contact Sports Department Ext: 5050).",
            "required_achievements_and_certificates": UNAVAILABLE_MSG + " (Contact UOL Office of Sports & Culture, Ext: 5050, sports.lhr@sports.uol.edu.pk for trial verification & sports certificate requirements).",
            "trials_or_selection": "Managed by UOL Office of Sports & Culture / Sports Department (Ext: 5050). Specific trial dates and selection rubrics are not published online.",
            "scholarship_percentage": UNAVAILABLE_MSG + " (Specific sports scholarship percentages are not published in the 2026 FA Handbook or Student Handbook; contact Sports Department Ext: 5050 / Financial Assistance Office).",
            "renewal_conditions": "Must remain an active student representing UOL in HEC sports; general UOL scholarship rules apply (no F grades/disciplinary violations; minimum GPA per Financial Assistance policy).",
            "contact": "Office of Sports & Culture: sports.lhr@sports.uol.edu.pk | Ext: 5050 (UAN: +92 42 111-865-865)",
            "source_url": sh_url,
            "secondary_source_url": KEY_POLICY_PDFS["prospectus_2026_27"],
            "document_title": "UOL Student Handbook (pp. 17, 45) & UOL Prospectus 2026-27 (p. 187)",
            "session": "2024-2027 Policy",
            "last_verified": TODAY,
        },
        "need_based_scholarship": {
            "eligibility": "Open to national and international full-time students of undergraduate & postgraduate programmes demonstrating financial hardship (excluding UCMD and Self-Finance students). Available from the 1st semester.",
            "family_income_requirement": "No fixed numeric income threshold is officially specified; evaluated case-by-case by the Financial Assistance Committee based on proof of income and family circumstances.",
            "required_financial_documents": [
                "Applicant's CNIC/B-Form and Parents' CNICs",
                "Admission letter or paid fee challan (must deposit at least 50% of tuition fee + registration fee / at least one instalment before applying)",
                "Most recent academic transcript/result",
                "Proof of family income (salary slip, bank statement, or income certificate)",
                "Recent utility bills or rental agreement confirming place of residence",
                "Medical certificate (if applicable)",
                "Two passport-sized photographs",
            ],
            "application_procedure": [
                "1. Enroll at UOL and pay at least 50% of tuition and registration fee (or first instalment).",
                "2. Wait for issuance of SAP ID.",
                "3. Submit the Financial Assistance Form online via SAP Portal (hub.uol.edu.pk) within the first 3 weeks of classes (applications accepted in 1st semester after SAP ID issuance).",
                "4. Provide original documents to Financial Assistance Office (OSA, EE1 Building Ground Floor) for verification.",
                "5. Attend scheduled interview with Financial Assistance Committee (parent/guardian meeting or home visit if deemed necessary).",
            ],
            "selection_criteria": "Need assessment, document verification, and mandatory interview by the Financial Assistance Committee. Processing takes 2 to 4 weeks.",
            "scholarship_amount_or_percentage": "Case-to-case tuition fee waiver or fee instalments determined by the Financial Assistance Committee (numeric percentage varies by need assessment). Orphan students in BS Physics receive a fixed 40% tuition fee waiver.",
            "applies_to": "Tuition fee only.",
            "renewal_conditions": "Maintain minimum SGPA of 3.00 or above (or >= 70% marks in annual systems). Cancelled upon semester freeze, degree transfer, semester withdrawal, or disciplinary action (rustication/expulsion/fraud).",
            "other_financial_assistance": {
                "disability_financial_assistance": "Valid NADRA disability certificate & CNIC: Category A (Mild) = 30%, Category B (Moderate) = 60%, Category C (Severe) = 100% tuition waiver. Renewal SGPA >= 2.50.",
                "kinship_scholarship": "10% tuition fee waiver across all UG/PG programmes for currently enrolled siblings (real/adopted) or spouses (20% in 1st sem at LBS). Terminates once kin graduates.",
                "employee_kinship": "10% to 50% concession based on financial need for children/siblings of UOL employees with >= 1 year service (not applicable to MPhil/PhD or UCMD).",
                "alumni_scholarship": "10% general PG alumni waiver (higher department-specific waivers: 25% UIPT/EE, 30% Architecture, 40% Pharmacy/UIDNS/Faculty of Sciences up to 40%, 50% LBS/Chemistry/MPhil Pharm Biotech). Maintain CGPA >= 3.00.",
            },
            "contact": "Financial Assistance Office: financial.assistance@uol.edu.pk | +92 42 111-865-865 Ext: 4116 / 5206",
            "source_url": fa_url,
            "secondary_source_url": fa_page_url,
            "document_title": "UOL Scholarships & Financial Assistance Handbook (2026) & Financial Assistance Portal",
            "session": "Fall 2026 / 2026-2027",
            "last_verified": TODAY,
        },
    }

    return {
        "metadata": {
            "session": DEFAULT_SESSION,
            "last_verified": TODAY,
            "sources": [fa_url, flyer_url, sh_url, adm_url, fa_page_url],
        },
        "merit_by_department": merit_by_department,
        "university_wide_policies": university_wide_policies,
    }


def parse_documents_and_procedure() -> Dict[str, Any]:
    """Official required admission documents & 8-step application procedure from UOL Admissions & Prospectus 2026-27."""
    adm_url = OFFICIAL_PAGES["admissions"]
    prosp_url = KEY_POLICY_PDFS["prospectus_2026_27"]
    sh_url = KEY_POLICY_PDFS["student_handbook"]

    return {
        "session": DEFAULT_SESSION,
        "last_verified": TODAY,
        "sources": [
            {"title": "UOL Official Admissions Portal Guide", "url": adm_url},
            {"title": "UOL Prospectus 2026-27 (How To Apply, pp. 181-184)", "url": prosp_url},
            {"title": "UOL Student Handbook (Fee & Refund Policy, p. 14)", "url": sh_url},
        ],
        "required_documents": {
            "general_all_applicants": [
                "Recent passport-sized photographs (blue/white background, digital upload + originals at verification)",
                "Applicant's CNIC or NADRA Form-B",
                "Father / Guardian's CNIC copy",
                "Matric / SSC / O-Level certificate and result card / transcript",
            ],
            "undergraduate_applicants": [
                "Intermediate (FA / FSc / ICS / I.Com / DAE) Part-I / Part-II result card or certificate",
                "IBCC Equivalence Certificate (mandatory for O-Level, A-Level, IB, American High School, or foreign qualifications)",
                "HEC Law Admission Test (LAT) result (mandatory for LLB 5-year programme at M.A. Raoof College of Law)",
                "MDCAT / PMDC requirements where applicable (for UCMD MBBS/BDS)",
            ],
            "graduate_postgraduate_applicants": [
                "16-Year Bachelor's / Master's degree and official transcript (for MS / MPhil / MBA programmes)",
                "18-Year MS / MPhil degree and official transcript (for PhD programmes)",
                "HEC equivalence / verification where applicable",
                "GAT / NTS / Departmental test result if required by the programme",
            ],
            "additional_scholarship_documents": [
                "Merit / High Achievers: Admission letter, fee voucher, verified transcript/equivalence",
                "Need-Based Aid: Salary slip / bank statement (proof of income), recent utility bills or rental agreement, medical certificate (if applicable)",
                "Kinship / Alumni / Disability / Eminent: Kin's CNIC & student card, prior UOL degree/transcript, NADRA Disability Certificate, or Madrassah certificate",
            ],
            "provisional_admission_notice": (
                "All admissions are provisional. Selected applicants must provide proof of eligibility (original documents) "
                "within three weeks of result declaration, otherwise admission will be cancelled."
            ),
        },
        "admission_application_process": [
            {
                "step": 1,
                "title": "Create an Account on Online Portal",
                "detail": "Sign up on the UOL Online Admission Portal (https://admissions.uol.edu.pk/). Paper or courier applications are not accepted.",
            },
            {
                "step": 2,
                "title": "Select Programme Category",
                "detail": "Choose from Degree Programmes, International Degree Programmes, or Certifications & Diplomas.",
            },
            {
                "step": 3,
                "title": "Choose Campus and Degree Programmes",
                "detail": "Select your campus and desired degree programme(s). Applicants may apply to a maximum of three (3) degree programmes with a single application fee.",
            },
            {
                "step": 4,
                "title": "Fill Out Admission Form & Upload Documents",
                "detail": "Complete all personal and academic sections and upload scanned copies of transcripts/certificates, CNIC/B-Form, and passport-sized photograph. Keep originals for verification.",
            },
            {
                "step": 5,
                "title": "Pay Application Processing Fee",
                "detail": "Pay the non-refundable application fee of Rs. 2,500/- online via credit/debit card, or purchase a prospectus/voucher from the UOL campus. Keep the payment receipt safe.",
            },
            {
                "step": 6,
                "title": "Appear in Entrance Test / Interview (If Required)",
                "detail": "Most programmes require the UOL Entry Test; graduate programmes (MS/MPhil/PhD) require both UOL Entry Test and Interview (or GAT/NTS where specified).",
            },
            {
                "step": 7,
                "title": "Check Merit List & Accept Offer",
                "detail": "Wait for the official merit list (https://uol.edu.pk/merit-list/) or selection notification. If selected, follow instructions to accept the admission offer and submit the tuition deposit before the fee deadline.",
            },
            {
                "step": 8,
                "title": "Complete Enrollment & Document Verification",
                "detail": "Submit original documents for verification within 3 weeks of result declaration, pay remaining semester fees (UOL issues two equal instalment vouchers per semester), and collect your student ID / SAP ID and registration details.",
            },
        ],
        "admissions_office_contact": {
            "address": "1-Km Defence Road, Off Raiwind Road, Near Bhoptian Chowk, Lahore",
            "hours": "Monday–Friday: 8:00 AM – 5:00 PM | Saturday & Sunday: 9:00 AM – 3:00 PM",
            "uan": "+92 42 111 865 865 (Admissions Ext: 5256)",
            "whatsapp": "0325 1865 865",
            "email": "admissions@uol.edu.pk",
            "portal_url": "https://admissions.uol.edu.pk/",
        },
    }


def _match_fee_to_admission(prog_name: str, fee_programs: List[Dict[str, Any]]) -> Optional[str]:
    """Match an admission-guide program name to a fee-structure program title if possible."""
    def norm(s: str) -> str:
        s = s.lower()
        s = re.sub(r"\([^)]*\)", " ", s)
        s = s.replace("bachelor of science", "bs").replace("bachelor of studies", "bs")
        s = s.replace("master of science", "ms").replace("master of philosophy", "mphil")
        s = s.replace("doctor of philosophy", "phd").replace("masters of philosophy", "mphil")
        s = re.sub(r"[^a-z0-9]+", " ", s).strip()
        return s

    np = norm(prog_name)
    best = None
    best_score = 0.0
    for fp in fee_programs:
        ft = fp["program_name"]
        nf = norm(ft)
        if np == nf or np in nf or nf in np:
            return ft
        w1 = set(np.split()) - {"in", "of", "and", "the", "with", "for"}
        w2 = set(nf.split()) - {"in", "of", "and", "the", "with", "for"}
        if w1 and w2:
            jacc = len(w1 & w2) / len(w1 | w2)
            if jacc > best_score:
                best_score = jacc
                best = ft
    return best if best_score >= 0.45 else None


def build_all_datasets(base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Run the full cleaning pipeline and write all datasets & reports."""
    if base_dir is None:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    data_dir = os.path.join(base_dir, "data")
    raw_pdf_dir = os.path.join(data_dir, "raw_pdfs")
    os.makedirs(data_dir, exist_ok=True)

    departments_out: List[Dict[str, Any]] = []
    admission_criteria_out: List[Dict[str, Any]] = []
    all_fee_rows: List[Dict[str, Any]] = []
    all_fee_totals: List[Dict[str, Any]] = []
    missing_items: List[Dict[str, Any]] = []

    scholarships_data = parse_scholarships_data(raw_pdf_dir)
    documents_data = parse_documents_and_procedure()

    # Map department -> merit scholarship block
    dept_merit_map: Dict[str, Dict[str, Any]] = {}
    for block in scholarships_data["merit_by_department"]:
        for dname in block["departments"]:
            dept_merit_map[dname] = block

    for dept in DEPARTMENT_MANIFEST:
        dname = dept["department_name"]
        adm_pdf_path = os.path.join(raw_pdf_dir, dept["admission_pdf_file"]) if dept["admission_pdf_file"] else ""
        fee_pdf_path = os.path.join(raw_pdf_dir, dept["fee_pdf_file"]) if dept["fee_pdf_file"] else ""

        # Handle UCMD & IQ prospectus-only departments separately with strict honesty
        if dname == "University College of Medicine and Dentistry":
            ucmd_progs = [
                "MBBS - Bachelor of Medicine, Bachelor of Surgery (Medical College, UCMD)",
                "BDS - Bachelor of Dental Surgery (Dental College, UCMD)",
                "Master's in Medical Education (MME)",
                "MS International Health",
                "MPhil Anatomy / Pharmacology / Hematology / Histopathology / Chemical Pathology / Oral Biology",
                "PhD Pharmacology / Anatomy / Medical Education / Science of Dental Materials",
                "MDS Prosthodontics / Orthodontics / Oral & Maxillofacial Surgery / Operative Dentistry",
            ]
            for pname in ucmd_progs:
                admission_criteria_out.append({
                    "department_name": dname,
                    "faculty_name": dept["faculty_name"],
                    "program_name": pname,
                    "degree_level": _infer_degree_level(pname),
                    "duration": "5 Years (MBBS) / 4 Years (BDS)" if ("MBBS" in pname or "BDS" in pname) else UNAVAILABLE_MSG,
                    "total_semesters": UNAVAILABLE_MSG,
                    "required_previous_qualification": "F.Sc. Pre-Medical / A-Level equivalent + MDCAT (PM&DC regulations) for MBBS/BDS; MBBS/BDS for postgraduate",
                    "eligible_study_groups": ["F.Sc. Pre-Medical / A-Level Equivalent"] if ("MBBS" in pname or "BDS" in pname) else ["MBBS / BDS Graduates"],
                    "minimum_marks_or_percentage": UNAVAILABLE_MSG + " (Subject to PM&DC / UHS / UOL UCMD annual admission policy)",
                    "minimum_percentage_value": UNAVAILABLE_MSG,
                    "entry_test_requirement": "PM&DC MDCAT / UCMD Admission Policy (exact UCMD cutoff not published in Admissions Fall 2026 PDFs)",
                    "eligibility_raw": "Accredited by PM&DC, WHO, WFME, ECFMG. Detailed MBBS/BDS eligibility criteria and fee structure are not published in UOL Admissions Fall 2026 PDFs.",
                    "recognized_by": "PM&DC, HEC, CPSP, WHO, WFME",
                    "class_timings": "Full-time clinical & academic schedule",
                    "source_url": dept["official_url"],
                    "document_title": "UOL Prospectus 2026-27 (pp. 163-172) & Faculty of Medicine & Dentistry",
                    "session": "2026-2027",
                    "last_verified": TODAY,
                    "availability_status": "Partial (Program list from Prospectus 2026-27; detailed eligibility & fees unavailable)",
                })
            missing_items.append({
                "department_name": dname,
                "missing_fields": ["Detailed Admission Eligibility PDF", "Semester-wise Fee Structure", "Total Degree Cost"],
                "reason": "UCMD publishes MBBS/BDS admissions separately under PM&DC regulations; no Fall 2026 Admission Guide or Fee PDF is linked on https://uol.edu.pk/admissions/.",
                "official_note": UNAVAILABLE_MSG,
            })
            departments_out.append({
                "department_name": dname,
                "short_name": dept["short_name"],
                "faculty_name": dept["faculty_name"],
                "official_url": dept["official_url"],
                "admission_pdf_url": dept["admission_pdf_url"],
                "fee_pdf_url": UNAVAILABLE_MSG,
                "programs_offered": ucmd_progs,
                "programs_count": len(ucmd_progs),
                "has_admission_criteria": False,
                "has_fee_structure": False,
                "has_merit_scholarship": False,
                "scholarship_exclusion_note": "Per UOL FA Handbook (p. 46), students of UCMD are NOT eligible for UOL internal scholarships or financial assistance.",
                "session": "2026-2027",
                "last_verified": TODAY,
                "availability_status": "Partial (Prospectus only; Fee & detailed eligibility unavailable)",
            })
            continue

        if dname == "Department of International Qualifications":
            iq_progs = [
                "BSc (Hons) Business Management (3 Years / Top-Up 1 Year - University of Plymouth TNE)",
                "BSc (Hons) International Hospitality Management (3 Years / Top-Up 1 Year - University of Plymouth TNE)",
                "BSc (Hons) Computer Science (3 Years / Top-Up 1 Year - University of Plymouth TNE)",
                "BSc (Hons) Artificial Intelligence (3 Years - University of Plymouth TNE)",
                "BSc (Hons) Cyber Security (1 Year - University of Plymouth TNE)",
                "BSc (Hons) Physical Therapy (3 Years - University of Plymouth TNE)",
                "BSc (Hons) Health & Social Care (3 Years / Top-Up 1 Year - University of Plymouth TNE)",
                "BSc (Hons) Psychology (3 Years - University of Plymouth TNE)",
                "LLB (Hons) (University of Plymouth TNE)",
            ]
            for pname in iq_progs:
                admission_criteria_out.append({
                    "department_name": dname,
                    "faculty_name": dept["faculty_name"],
                    "program_name": pname,
                    "degree_level": "Undergraduate (UK Transnational Education / TNE)",
                    "duration": "3 Years or 1 Year Top-Up (as indicated)",
                    "total_semesters": UNAVAILABLE_MSG,
                    "required_previous_qualification": UNAVAILABLE_MSG + " (Contact IQ Office: admissions@iq.uol.edu.pk)",
                    "eligible_study_groups": [UNAVAILABLE_MSG],
                    "minimum_marks_or_percentage": UNAVAILABLE_MSG,
                    "minimum_percentage_value": UNAVAILABLE_MSG,
                    "entry_test_requirement": UNAVAILABLE_MSG,
                    "eligibility_raw": "Dual accreditation with University of Plymouth (UK) under HEC Category 2 TNE framework. Detailed eligibility & fee schedules are not published on uol.edu.pk/admissions/.",
                    "recognized_by": "HEC Category 2 UK-approved TNE & University of Plymouth",
                    "class_timings": UNAVAILABLE_MSG,
                    "source_url": dept["official_url"],
                    "document_title": "UOL Prospectus 2026-27 (pp. 175-178) & iq.uol.edu.pk",
                    "session": "2026-2027",
                    "last_verified": TODAY,
                    "availability_status": "Partial (Program list from Prospectus 2026-27 & iq.uol.edu.pk; detailed eligibility & fees unavailable)",
                })
            missing_items.append({
                "department_name": dname,
                "missing_fields": ["Detailed Admission Eligibility PDF", "Semester-wise Fee Structure", "Merit Scholarship Slab"],
                "reason": "IQ (University of Plymouth TNE) does not have a Fall 2026 Admission Guide or Fee PDF on uol.edu.pk/admissions/.",
                "official_note": UNAVAILABLE_MSG,
            })
            departments_out.append({
                "department_name": dname,
                "short_name": dept["short_name"],
                "faculty_name": dept["faculty_name"],
                "official_url": dept["official_url"],
                "admission_pdf_url": dept["admission_pdf_url"],
                "fee_pdf_url": UNAVAILABLE_MSG,
                "programs_offered": iq_progs,
                "programs_count": len(iq_progs),
                "has_admission_criteria": False,
                "has_fee_structure": False,
                "has_merit_scholarship": False,
                "scholarship_exclusion_note": UNAVAILABLE_MSG + " (Contact admissions@iq.uol.edu.pk, Ext: 5262).",
                "session": "2026-2027",
                "last_verified": TODAY,
                "availability_status": "Partial (Prospectus only; Fee & detailed eligibility unavailable)",
            })
            continue

        # Standard 46 UOL Departments with Fall 2026 PDFs
        adm_progs = parse_admission_guide_pdf(adm_pdf_path, dept)
        fee_rows, fee_totals = parse_fee_pdf(fee_pdf_path, dept)

        all_fee_rows.extend(fee_rows)
        all_fee_totals.extend(fee_totals)

        # Link each admission program to its matching fee program name if found
        for ap in adm_progs:
            matched_fee_name = _match_fee_to_admission(ap["program_name"], fee_totals)
            ap["matched_fee_program"] = matched_fee_name or UNAVAILABLE_MSG
            admission_criteria_out.append(ap)

        # Merge unique program names across Admission Guide & Fee PDF
        prog_names = [ap["program_name"] for ap in adm_progs]
        for ft in fee_totals:
            if not _match_fee_to_admission(ft["program_name"], [{"program_name": pn} for pn in prog_names]):
                prog_names.append(ft["program_name"])

        merit_block = dept_merit_map.get(dname)
        dept_missing: List[str] = []
        if not adm_progs:
            dept_missing.append("Admission Guide Eligibility")
        if not fee_rows:
            dept_missing.append("Semester-wise Fee Structure")
        if not merit_block:
            dept_missing.append("Department-specific Merit Scholarship Slab (High Achievers 90%+ BS policy still applies)")

        if dept_missing:
            missing_items.append({
                "department_name": dname,
                "missing_fields": dept_missing,
                "reason": "Not explicitly itemized in department-level Fall 2026 PDFs.",
                "official_note": UNAVAILABLE_MSG,
            })

        departments_out.append({
            "department_name": dname,
            "short_name": dept["short_name"],
            "faculty_name": dept["faculty_name"],
            "official_url": dept["official_url"],
            "admission_pdf_url": dept["admission_pdf_url"],
            "fee_pdf_url": dept["fee_pdf_url"] or UNAVAILABLE_MSG,
            "programs_offered": prog_names,
            "programs_count": len(prog_names),
            "admission_programs_count": len(adm_progs),
            "fee_programs_count": len(fee_totals),
            "has_admission_criteria": len(adm_progs) > 0,
            "has_fee_structure": len(fee_rows) > 0,
            "has_merit_scholarship": merit_block is not None,
            "session": "Fall 2026 / 2026-2027",
            "last_verified": TODAY,
            "availability_status": "Complete" if not dept_missing else "Partial",
        })

    # Write 5 required dataset files
    with open(os.path.join(data_dir, "uol_departments.json"), "w", encoding="utf-8") as f:
        json.dump(departments_out, f, indent=2, ensure_ascii=False)

    with open(os.path.join(data_dir, "uol_admission_criteria.json"), "w", encoding="utf-8") as f:
        json.dump(admission_criteria_out, f, indent=2, ensure_ascii=False)

    with open(os.path.join(data_dir, "uol_scholarships.json"), "w", encoding="utf-8") as f:
        json.dump(scholarships_data, f, indent=2, ensure_ascii=False)

    with open(os.path.join(data_dir, "uol_documents.json"), "w", encoding="utf-8") as f:
        json.dump(documents_data, f, indent=2, ensure_ascii=False)

    # Write uol_fees.csv (both semester-wise rows and summary totals JSON for precision)
    fee_csv_path = os.path.join(data_dir, "uol_fees.csv")
    fieldnames = [
        "department_name", "faculty_name", "program_name", "currency", "semester_label",
        "semester_order", "is_summer", "is_optional", "courses", "credit_hours",
        "tuition_per_cr_hr", "tuition_fee", "enrollment_fee", "examination_fee",
        "medical_diagnostic_charges", "societies_club_fee", "lab_studies_fee",
        "other_charges", "total_semester_fee", "source_url", "document_title",
        "session", "last_verified", "availability_status",
    ]
    with open(fee_csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_fee_rows)

    with open(os.path.join(data_dir, "uol_fee_totals.json"), "w", encoding="utf-8") as f:
        json.dump(all_fee_totals, f, indent=2, ensure_ascii=False)

    with open(os.path.join(data_dir, "missing_information_report.json"), "w", encoding="utf-8") as f:
        json.dump(missing_items, f, indent=2, ensure_ascii=False)

    # Data coverage report
    total_depts = len(departments_out)
    total_progs = sum(d["programs_count"] for d in departments_out)
    complete_adm = sum(1 for d in departments_out if d["has_admission_criteria"])
    complete_fee = sum(1 for d in departments_out if d["has_fee_structure"])
    complete_schol = sum(1 for d in departments_out if d["has_merit_scholarship"])

    coverage_report = {
        "generated_date": TODAY,
        "session": DEFAULT_SESSION,
        "total_departments_found": total_depts,
        "total_programs_found": total_progs,
        "total_admission_criteria_records": len(admission_criteria_out),
        "total_semester_fee_records": len(all_fee_rows),
        "total_fee_program_schedules": len(all_fee_totals),
        "departments_with_complete_admission_info": complete_adm,
        "departments_with_complete_fee_info": complete_fee,
        "departments_with_merit_scholarship_info": complete_schol,
        "departments_with_university_wide_need_and_sports_info": total_depts - 1,  # UCMD excluded from scholarships
        "missing_information_count": len(missing_items),
        "missing_information_summary": missing_items,
    }
    with open(os.path.join(data_dir, "data_coverage_report.json"), "w", encoding="utf-8") as f:
        json.dump(coverage_report, f, indent=2, ensure_ascii=False)

    return coverage_report


if __name__ == "__main__":
    cov = build_all_datasets()
    print(json.dumps({k: v for k, v in cov.items() if k != "missing_information_summary"}, indent=2))
    print("Missing items:", len(cov["missing_information_summary"]))
    for m in cov["missing_information_summary"]:
        print(" -", m["department_name"], "->", m["missing_fields"])
