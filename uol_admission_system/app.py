"""
UOL AI-Based Admission & Scholarship Guidance System
Streamlit Web Application (Fall 2026 / 2026-2027 Verified Official Data)
"""

from __future__ import annotations

import html
import io
import os
from typing import Any, Dict, List, Optional

import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image

from modules.database_manager import (
    DEFAULT_DB_PATH,
    get_all_departments,
    get_department_bundle,
    get_global_policy,
    init_and_populate_db,
)
from modules.department_search import DepartmentSearcher
from modules.rag_engine import answer_question, get_suggested_questions

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "assets", "logo.png")
UNAVAILABLE_MSG = "Official information not available. Please contact the UOL Admission Office."

st.set_page_config(
    page_title="UOL AI Admission & Scholarship Guidance",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# Cached resource & helpers
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading official UOL database & search index...")
def load_resources() -> tuple[DepartmentSearcher, List[Dict[str, Any]]]:
    if not os.path.exists(DEFAULT_DB_PATH):
        init_and_populate_db()
    searcher = DepartmentSearcher(DEFAULT_DB_PATH)
    departments = get_all_departments(DEFAULT_DB_PATH)
    return searcher, departments


@st.cache_data(show_spinner=False)
def load_resized_logo(path: str, max_width: int = 480) -> Optional[bytes]:
    """Safely load and downscale oversized logo PNG to prevent PIL DecompressionBombError."""
    if not os.path.exists(path):
        return None
    prev_limit = Image.MAX_IMAGE_PIXELS
    try:
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(path) as img:
            if img.width > max_width:
                new_h = max(1, int(img.height * (max_width / img.width)))
                img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return None
    finally:
        Image.MAX_IMAGE_PIXELS = prev_limit


def _fmt_money(val: Any, currency: str = "PKR") -> str:
    if val is None or str(val).strip() == "":
        return UNAVAILABLE_MSG
    s = str(val).strip()
    try:
        num = int(float(s.replace(",", "")))
        return f"{currency} {num:,}"
    except ValueError:
        return s


def _safe_int(val: Any) -> int:
    try:
        return int(float(str(val).replace(",", "").strip()))
    except Exception:
        return 0


def _inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .main .block-container {
            padding-top: 1.2rem;
            padding-bottom: 2.5rem;
            max-width: 1240px;
        }
        .uol-hero {
            background: linear-gradient(135deg, #00562D 0%, #007A40 65%, #0D8C4D 100%);
            color: #FFFFFF;
            padding: 1.4rem 1.7rem;
            border-radius: 14px;
            box-shadow: 0 8px 24px rgba(0, 86, 45, 0.14);
            margin-bottom: 1.1rem;
        }
        .uol-hero h1 {
            margin: 0;
            font-size: 1.7rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: #FFFFFF;
        }
        .uol-hero p {
            margin: 0.35rem 0 0 0;
            font-size: 0.96rem;
            color: #E7F5ED;
        }
        .uol-badge {
            display: inline-block;
            background: rgba(255, 255, 255, 0.16);
            border: 1px solid rgba(255, 255, 255, 0.28);
            color: #FFFFFF;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            margin-right: 0.4rem;
            margin-top: 0.45rem;
        }
        .dept-card {
            background: #FFFFFF;
            border: 1px solid #D9E8DF;
            border-left: 5px solid #006837;
            border-radius: 12px;
            padding: 1.15rem 1.35rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.03);
        }
        .dept-card h2 {
            margin: 0 0 0.25rem 0;
            font-size: 1.4rem;
            color: #0B3B24;
        }
        .section-header {
            border-bottom: 2px solid #D9E8DF;
            padding-bottom: 0.35rem;
            margin-top: 1.3rem;
            margin-bottom: 0.85rem;
            color: #0B3B24;
            font-weight: 700;
            font-size: 1.18rem;
        }
        .step-card {
            background: #FFFFFF;
            border: 1px solid #DDEAE2;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.6rem;
        }
        .step-num {
            display: inline-block;
            background: #006837;
            color: #FFFFFF;
            font-weight: 700;
            font-size: 0.8rem;
            padding: 0.12rem 0.52rem;
            border-radius: 999px;
            margin-right: 0.45rem;
        }
        .info-pill {
            display: inline-block;
            background: #EDF4F0;
            color: #0B4F30;
            border: 1px solid #CBE0D3;
            padding: 0.15rem 0.55rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            margin-right: 0.35rem;
        }
        .warn-box {
            background: #FFF8E7;
            border: 1px solid #F2D388;
            border-left: 4px solid #C88A14;
            border-radius: 8px;
            padding: 0.8rem 1rem;
            color: #5C3D00;
            margin: 0.6rem 0;
        }
        div[data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #DCE9E1;
            border-radius: 10px;
            padding: 0.7rem 0.9rem;
        }
        @media (max-width: 768px) {
            .uol-hero h1 { font-size: 1.3rem; }
            .dept-card h2 { font-size: 1.15rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _select_department(dept_name: str, clear_query: bool = True) -> None:
    st.session_state["selected_department"] = dept_name
    if clear_query:
        st.session_state["dept_query_input"] = ""
        st.session_state["last_applied_query"] = ""


def _reset_search() -> None:
    st.session_state["dept_query_input"] = ""
    st.session_state["last_applied_query"] = ""


def _on_sidebar_dept_change() -> None:
    chosen = st.session_state.get("sidebar_dept_select")
    if chosen:
        _select_department(chosen, clear_query=True)


# ---------------------------------------------------------------------------
# Section Renderers (All 7 required outputs)
# ---------------------------------------------------------------------------
def render_department_header(bundle: Dict[str, Any]) -> None:
    dept = bundle["department"]
    status = dept.get("availability_status", "Complete")
    official_url = dept.get("official_url", "")
    adm_pdf = dept.get("admission_pdf_url", "")
    fee_pdf = dept.get("fee_pdf_url", "")

    links_html: List[str] = []
    if official_url and official_url != UNAVAILABLE_MSG:
        links_html.append(f'<a href="{html.escape(official_url)}" target="_blank">Official Department Page</a>')
    if adm_pdf and adm_pdf != UNAVAILABLE_MSG:
        links_html.append(f'<a href="{html.escape(adm_pdf)}" target="_blank">Admission Guide PDF</a>')
    if fee_pdf and fee_pdf != UNAVAILABLE_MSG:
        links_html.append(f'<a href="{html.escape(fee_pdf)}" target="_blank">Fee Structure PDF</a>')
    links_str = " &nbsp;|&nbsp; ".join(links_html) if links_html else html.escape(UNAVAILABLE_MSG)

    st.markdown(
        f"""
        <div class="dept-card">
            <h2>{html.escape(dept['department_name'])}</h2>
            <div style="margin-bottom:0.45rem;">
                <span class="info-pill">Short Name: {html.escape(dept.get('short_name') or 'N/A')}</span>
                <span class="info-pill">{html.escape(dept.get('faculty_name', ''))}</span>
                <span class="info-pill">Session: {html.escape(dept.get('session', 'Fall 2026 / 2026-2027'))}</span>
                <span class="info-pill">Verified: {html.escape(dept.get('last_verified', ''))}</span>
                <span class="info-pill">Status: {html.escape(status)}</span>
            </div>
            <div style="font-size:0.9rem;">🔗 <strong>Official Sources:</strong> {links_str}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Degree Programmes", dept.get("programs_count", 0))
    c2.metric("Admission Criteria Records", len(bundle.get("admission_criteria", [])))
    c3.metric("Fee Schedules", len(bundle.get("fee_totals", [])))
    merit_status = (
        "Excluded (UCMD)"
        if dept.get("scholarship_exclusion_note") and "NOT eligible" in dept["scholarship_exclusion_note"]
        else ("Published Slabs" if dept.get("has_merit_scholarship") else "High Achievers / Contact")
    )
    c4.metric("Merit Scholarship Info", merit_status)


def render_section_1_programs(bundle: Dict[str, Any]) -> None:
    st.markdown('<div class="section-header">1. Available Degree Programmes</div>', unsafe_allow_html=True)
    dept = bundle["department"]
    adm = bundle.get("admission_criteria", [])
    offered = dept.get("programs_offered", [])

    if adm:
        rows = [
            {
                "Programme Name": a["program_name"],
                "Degree Level": a.get("degree_level") or UNAVAILABLE_MSG,
                "Duration": (a.get("duration") or UNAVAILABLE_MSG).replace("•", "").strip(),
                "Semesters": a.get("total_semesters") or "—",
                "Class Timings": (a.get("class_timings") or "—").replace("•", "").strip(),
                "Recognized / Accredited By": (a.get("recognized_by") or "HEC").replace("•", "").strip(),
            }
            for a in adm
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

        # Also list any additional prospectus/fee program names not in admission_criteria
        adm_names_low = {a["program_name"].lower() for a in adm}
        extra = [p for p in offered if p.lower() not in adm_names_low]
        if extra:
            with st.expander(f"Additional Listed Programme Titles / Fee Tracks ({len(extra)})", expanded=False):
                for p in extra:
                    st.markdown(f"- {p}")
    elif offered:
        st.info("Listed programmes from official UOL Prospectus / Department registry:")
        for p in offered:
            st.markdown(f"- **{p}**")
    else:
        st.warning(UNAVAILABLE_MSG)


def render_section_2_and_3_eligibility_and_entry_test(bundle: Dict[str, Any]) -> None:
    adm = bundle.get("admission_criteria", [])
    dept = bundle["department"]

    st.markdown(
        '<div class="section-header">2. Admission Eligibility, Previous Education &amp; Minimum Marks</div>',
        unsafe_allow_html=True,
    )
    if not adm:
        st.warning(
            f"{UNAVAILABLE_MSG}\n\n"
            f"Detailed Fall 2026 admission criteria PDF is not published on `https://uol.edu.pk/admissions/` "
            f"for **{dept['department_name']}**. Official reference: {dept.get('admission_pdf_url', UNAVAILABLE_MSG)}"
        )
    else:
        summary_rows = []
        for a in adm:
            groups = ", ".join(a.get("eligible_study_groups") or []) or "See official details"
            summary_rows.append(
                {
                    "Programme": a["program_name"],
                    "Previous Qualification": a.get("required_previous_qualification") or UNAVAILABLE_MSG,
                    "Minimum Marks / CGPA": a.get("minimum_marks_or_percentage") or UNAVAILABLE_MSG,
                    "Study Groups / Notes": groups,
                }
            )
        st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)

        with st.expander("View Full Official Eligibility Rules & Source Links per Programme", expanded=False):
            for a in adm:
                st.markdown(f"**{a['program_name']}** _({a.get('degree_level', '')})_")
                raw_text = (a.get("eligibility_raw") or UNAVAILABLE_MSG).strip()
                st.text(raw_text)
                src_url = a.get("source_url") or dept.get("admission_pdf_url", "")
                st.caption(
                    f"Source: {a.get('document_title', 'UOL Official Guide')} | "
                    f"Session: {a.get('session', 'Fall 2026')} | Verified: {a.get('last_verified', '')} | {src_url}"
                )
                st.divider()

    st.markdown('<div class="section-header">3. Entry Test Requirements</div>', unsafe_allow_html=True)
    if not adm:
        st.warning(UNAVAILABLE_MSG)
    else:
        test_rows = [
            {
                "Programme": a["program_name"],
                "Degree Level": a.get("degree_level", ""),
                "Entry Test / Interview Requirement": a.get("entry_test_requirement") or UNAVAILABLE_MSG,
                "Session": a.get("session", "Fall 2026"),
            }
            for a in adm
        ]
        st.dataframe(pd.DataFrame(test_rows), width="stretch", hide_index=True)


def render_section_4_scholarships(bundle: Dict[str, Any]) -> None:
    st.markdown(
        '<div class="section-header">4. Merit, Sports &amp; Need-Based Scholarships</div>',
        unsafe_allow_html=True,
    )
    dept = bundle["department"]
    merit = bundle.get("merit_scholarship")
    uwp = bundle.get("global_policies", {}).get("university_wide_policies", {})

    if dept.get("scholarship_exclusion_note"):
        st.markdown(
            f'<div class="warn-box"><strong>Important Official Policy Notice:</strong> {html.escape(dept["scholarship_exclusion_note"])}</div>',
            unsafe_allow_html=True,
        )

    tab_merit, tab_sports, tab_need = st.tabs(
        ["🏆 Merit Scholarships", "⚽ Sports Scholarship", "🤝 Need-Based & Other Financial Aid"]
    )

    with tab_merit:
        if merit and merit.get("slabs"):
            st.markdown(f"**Programmes Covered:** {merit.get('programs_covered', 'Department Programmes')}")
            slab_df = pd.DataFrame(
                [
                    {
                        "Marks / Eligibility Range": s.get("marks_range", ""),
                        "Tuition Fee Scholarship": s.get("scholarship_percentage", ""),
                    }
                    for s in merit["slabs"]
                ]
            )
            st.dataframe(slab_df, width="stretch", hide_index=True)
            if merit.get("note"):
                st.info(f"**Note:** {merit['note']}")
            if merit.get("pg_note"):
                st.info(f"**Postgraduate / Alumni Note:** {merit['pg_note']}")
            st.caption(
                f"Official Sources: {merit.get('source_url', '')} "
                + (f"| {merit.get('secondary_source_url', '')}" if merit.get("secondary_source_url") else "")
            )
        else:
            st.warning(
                f"{UNAVAILABLE_MSG} (No department-specific merit slab table is itemized in Fall 2026 PDFs for **{dept['department_name']}**.)"
            )

        gen = uwp.get("merit_scholarship_general_rules", {})
        if gen:
            with st.expander("University-Wide High Achievers & Merit Renewal Rules (FA Handbook 2026)", expanded=True):
                st.markdown(f"- **Applies To:** {gen.get('applies_to', '')}")
                st.markdown(f"- **High Achievers (All BS Programmes):** {gen.get('high_achievers_bs_policy', '')}")
                st.markdown(f"- **Renewal & Academic Excellence Policy:** {gen.get('renewal_requirements', '')}")
                if gen.get("exclusions"):
                    st.markdown("**Exclusions:**")
                    for ex in gen["exclusions"]:
                        st.markdown(f"  - {ex}")
                st.caption(
                    f"Source: {gen.get('document_title', '')} | Session: {gen.get('session', '')} | {gen.get('source_url', '')}"
                )

    with tab_sports:
        sp = uwp.get("sports_scholarship", {})
        if not sp:
            st.warning(UNAVAILABLE_MSG)
        else:
            st.markdown(f"- **Eligibility:** {sp.get('eligibility', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Eligible Sports:** {sp.get('eligible_sports', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Scholarship Percentage:** {sp.get('scholarship_percentage', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Required Achievements & Certificates:** {sp.get('required_achievements_and_certificates', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Trials / Selection:** {sp.get('trials_or_selection', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Renewal Conditions:** {sp.get('renewal_conditions', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Sports Office Contact:** {sp.get('contact', '')}")
            st.caption(
                f"Sources: {sp.get('document_title', '')} | Session: {sp.get('session', '')} | "
                f"{sp.get('source_url', '')} | {sp.get('secondary_source_url', '')}"
            )

    with tab_need:
        nb = uwp.get("need_based_scholarship", {})
        if not nb:
            st.warning(UNAVAILABLE_MSG)
        else:
            st.markdown(f"- **Eligibility:** {nb.get('eligibility', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Family Income Requirement:** {nb.get('family_income_requirement', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Scholarship Amount / Waiver:** {nb.get('scholarship_amount_or_percentage', UNAVAILABLE_MSG)}")
            st.markdown(f"- **Applies To:** {nb.get('applies_to', '')}")
            st.markdown(f"- **Selection Criteria:** {nb.get('selection_criteria', '')}")
            st.markdown(f"- **Renewal Conditions:** {nb.get('renewal_conditions', '')}")

            col_doc, col_proc = st.columns(2)
            with col_doc:
                st.markdown("**Required Financial Documents:**")
                for doc_item in nb.get("required_financial_documents", []):
                    st.markdown(f"- {doc_item}")
            with col_proc:
                st.markdown("**Application Procedure (SAP Portal):**")
                for step_item in nb.get("application_procedure", []):
                    st.markdown(f"- {step_item}")

            other_fa = nb.get("other_financial_assistance", {})
            if other_fa:
                with st.expander("Other Official UOL Scholarships (Disability, Kinship, Alumni)", expanded=False):
                    for k, v in other_fa.items():
                        st.markdown(f"- **{k.replace('_', ' ').title()}:** {v}")

            st.markdown(f"**Financial Assistance Office:** {nb.get('contact', '')}")
            st.caption(
                f"Sources: {nb.get('document_title', '')} | Session: {nb.get('session', '')} | "
                f"{nb.get('source_url', '')} | {nb.get('secondary_source_url', '')}"
            )


def render_section_5_fees(bundle: Dict[str, Any]) -> None:
    st.markdown(
        '<div class="section-header">5. Semester-Wise Fees &amp; Total Degree Cost</div>',
        unsafe_allow_html=True,
    )
    fee_totals = bundle.get("fee_totals", [])
    sem_fees = bundle.get("semester_fees", [])
    dept = bundle["department"]

    if not fee_totals or not sem_fees:
        st.warning(
            f"{UNAVAILABLE_MSG}\n\n"
            f"No official Fall 2026 semester-wise fee schedule PDF is published for **{dept['department_name']}**."
        )
        return

    # Comparison table of all programs in this department
    comp_rows = [
        {
            "Programme": ft["program_name"],
            "Currency": ft.get("currency", "PKR"),
            "Regular Semesters": ft.get("regular_semesters_count", 0),
            "Summer Track": "Yes" if ft.get("has_summer_semester") else "No",
            "Registration Fee (Once)": _fmt_money(ft.get("registration_fee_once"), ft.get("currency", "PKR")),
            "Total Semesters Fee": _fmt_money(ft.get("total_semesters_fee"), ft.get("currency", "PKR")),
            "Total Degree Cost": _fmt_money(ft.get("total_degree_cost"), ft.get("currency", "PKR")),
        }
        for ft in fee_totals
    ]
    st.dataframe(pd.DataFrame(comp_rows), width="stretch", hide_index=True)

    prog_names = [ft["program_name"] for ft in fee_totals]
    selected_prog = st.selectbox(
        "Select a programme to inspect full semester-by-semester fee breakdown:",
        prog_names,
        key=f"fee_prog_{dept['department_name']}",
    )

    ft_sel = next((ft for ft in fee_totals if ft["program_name"] == selected_prog), fee_totals[0])
    curr = ft_sel.get("currency", "PKR")
    sems_sel = [s for s in sem_fees if s["program_name"] == selected_prog]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Registration Fee (Once)", _fmt_money(ft_sel.get("registration_fee_once"), curr))
    m2.metric("Total Semesters Fee", _fmt_money(ft_sel.get("total_semesters_fee"), curr))
    m3.metric("Total Degree Cost", _fmt_money(ft_sel.get("total_degree_cost"), curr))
    m4.metric("Regular Semesters", ft_sel.get("regular_semesters_count", 0))

    st.caption(
        f"**Admission Fee Note:** {ft_sel.get('admission_fee', 'See official fee PDF')} | "
        f"**Session:** {ft_sel.get('session', 'Fall 2026')} | "
        f"**Verified:** {ft_sel.get('last_verified', '')} | "
        f"**Source:** {ft_sel.get('source_url', '')}"
    )

    if sems_sel:
        table_rows = []
        chart_rows = []
        for s in sems_sel:
            label = s.get("semester_label", "")
            tags = []
            if s.get("is_summer"):
                tags.append("Summer")
            if s.get("is_optional"):
                tags.append("Optional")
            display_label = f"{label} ({', '.join(tags)})" if tags else label

            table_rows.append(
                {
                    "Semester": display_label,
                    "Courses": s.get("courses", ""),
                    "Credit Hours": s.get("credit_hours", ""),
                    f"Tuition / Cr.Hr ({curr})": _fmt_money(s.get("tuition_per_cr_hr"), curr),
                    f"Tuition Fee ({curr})": _fmt_money(s.get("tuition_fee"), curr),
                    f"Enrollment ({curr})": _fmt_money(s.get("enrollment_fee"), curr),
                    f"Exam Fee ({curr})": _fmt_money(s.get("examination_fee"), curr),
                    f"Medical ({curr})": _fmt_money(s.get("medical_diagnostic_charges"), curr),
                    f"Societies ({curr})": _fmt_money(s.get("societies_club_fee"), curr),
                    f"Lab ({curr})": _fmt_money(s.get("lab_studies_fee"), curr),
                    f"Other ({curr})": _fmt_money(s.get("other_charges"), curr),
                    f"Total Semester Fee ({curr})": _fmt_money(s.get("total_semester_fee"), curr),
                }
            )
            chart_rows.append(
                {
                    "Order": len(chart_rows) + 1,
                    "Semester": display_label,
                    "Tuition Fee": _safe_int(s.get("tuition_fee")),
                    "Non-Tuition / Other Fees": max(
                        0, _safe_int(s.get("total_semester_fee")) - _safe_int(s.get("tuition_fee"))
                    ),
                }
            )

        st.dataframe(pd.DataFrame(table_rows), width="stretch", hide_index=True)

        # Interactive Altair chart
        chart_df = pd.DataFrame(chart_rows).melt(
            id_vars=["Order", "Semester"],
            value_vars=["Tuition Fee", "Non-Tuition / Other Fees"],
            var_name="Component",
            value_name=f"Amount ({curr})",
        )
        chart = (
            alt.Chart(chart_df)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Semester:N", sort=alt.SortField("Order"), title="Semester"),
                y=alt.Y(f"Amount ({curr}):Q", title=f"Amount ({curr})"),
                color=alt.Color(
                    "Component:N",
                    scale=alt.Scale(range=["#006837", "#C89B3C"]),
                ),
                tooltip=["Semester", "Component", f"Amount ({curr})"],
            )
            .properties(height=300, title=f"Semester-Wise Fee Breakdown — {selected_prog}")
        )
        st.altair_chart(chart, width="stretch")

        # Download CSV for this department
        export_df = pd.DataFrame(sem_fees)
        st.download_button(
            label=f"⬇️ Download Official Fee Schedule CSV ({dept.get('short_name') or 'Department'})",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name=f"uol_fees_{(dept.get('short_name') or 'dept').lower().replace(' ', '_')}.csv",
            mime="text/csv",
        )


def render_section_6_and_7_docs_and_procedure(bundle: Dict[str, Any]) -> None:
    docs_data = bundle.get("global_policies", {}).get("documents_and_procedure", {})
    req_docs = docs_data.get("required_documents", {})
    steps = docs_data.get("admission_application_process", [])
    contact = docs_data.get("admissions_office_contact", {})
    sources = docs_data.get("sources", [])

    st.markdown('<div class="section-header">6. Required Admission Documents</div>', unsafe_allow_html=True)
    if not req_docs:
        st.warning(UNAVAILABLE_MSG)
    else:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**General (All Applicants)**")
            for item in req_docs.get("general_all_applicants", []):
                st.markdown(f"- {item}")
            st.markdown("**Undergraduate Applicants**")
            for item in req_docs.get("undergraduate_applicants", []):
                st.markdown(f"- {item}")
        with c2:
            st.markdown("**Graduate / Postgraduate Applicants**")
            for item in req_docs.get("graduate_postgraduate_applicants", []):
                st.markdown(f"- {item}")
            st.markdown("**Additional Scholarship Documents**")
            for item in req_docs.get("additional_scholarship_documents", []):
                st.markdown(f"- {item}")

        if req_docs.get("provisional_admission_notice"):
            st.info(f"**Provisional Admission Notice:** {req_docs['provisional_admission_notice']}")

    st.markdown('<div class="section-header">7. Complete Admission Procedure &amp; Official Contact</div>', unsafe_allow_html=True)
    if not steps:
        st.warning(UNAVAILABLE_MSG)
    else:
        col_left, col_right = st.columns(2)
        for idx, s in enumerate(steps):
            target_col = col_left if idx % 2 == 0 else col_right
            with target_col:
                st.markdown(
                    f"""
                    <div class="step-card">
                        <div><span class="step-num">Step {s.get('step')}</span> <strong>{html.escape(s.get('title', ''))}</strong></div>
                        <div style="margin-top:0.35rem; font-size:0.9rem; color:#2B4536;">{html.escape(s.get('detail', ''))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    if contact:
        st.markdown("**UOL Admissions Office Contact & Portal**")
        cc1, cc2, cc3 = st.columns(3)
        cc1.markdown(
            f"**Online Portal:** [{contact.get('portal_url', '')}]({contact.get('portal_url', '')})  \n"
            f"**Email:** {contact.get('email', '')}"
        )
        cc2.markdown(
            f"**UAN:** {contact.get('uan', '')}  \n"
            f"**WhatsApp:** {contact.get('whatsapp', '')}"
        )
        cc3.markdown(
            f"**Campus:** {contact.get('address', '')}  \n"
            f"**Hours:** {contact.get('hours', '')}"
        )

    if sources:
        src_links = " | ".join(f"[{s['title']}]({s['url']})" for s in sources)
        st.caption(
            f"Session: {docs_data.get('session', 'Fall 2026 / 2026-2027')} | "
            f"Verified: {docs_data.get('last_verified', '')} | Sources: {src_links}"
        )


def render_ai_rag_tab(selected_dept: str) -> None:
    st.subheader("🤖 AI Admission & Scholarship Assistant (Grounded RAG)")
    st.caption(
        "Ask any question about eligibility, entry tests, semester fees, scholarships, documents, "
        "or the admission procedure. Answers are strictly grounded in official UOL Fall 2026 / 2026-2027 records."
    )

    scope_choice = st.radio(
        "Knowledge Scope:",
        [f"Focused on {selected_dept}", "All UOL Departments & University-Wide Policies"],
        horizontal=True,
    )
    scoped_dept = selected_dept if scope_choice.startswith("Focused") else None

    if "rag_messages" not in st.session_state:
        st.session_state["rag_messages"] = []

    st.markdown("**Quick Questions:**")
    q_cols = st.columns(2)
    for idx, sq in enumerate(get_suggested_questions(selected_dept)):
        if q_cols[idx % 2].button(sq, key=f"sq_{idx}", width="stretch"):
            st.session_state["pending_rag_prompt"] = sq

    # Display chat history
    for msg in st.session_state["rag_messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                with st.expander("Verified Official UOL Sources Used", expanded=False):
                    for src in msg["sources"]:
                        st.markdown(
                            f"- **{src['title']}** _(Session: {src['session']})_ — [{src['source_url']}]({src['source_url']})"
                        )

    user_input = st.chat_input(f"Ask about {selected_dept} or UOL admissions...")
    prompt = st.session_state.pop("pending_rag_prompt", None) or user_input

    if prompt:
        st.session_state["rag_messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Retrieving verified UOL records and generating grounded answer..."):
                res = answer_question(
                    question=prompt,
                    department_name=scoped_dept,
                    chat_history=st.session_state["rag_messages"][:-1],
                )
            st.markdown(res["answer"])
            mode_note = (
                f"Model: `{res['model']}` (Groq Grounded RAG)"
                if res["used_llm"]
                else f"Mode: `{res['model']}` (Direct Verified Database Extract)"
            )
            st.caption(mode_note)
            if res.get("sources"):
                with st.expander("Verified Official UOL Sources Used", expanded=False):
                    for src in res["sources"]:
                        st.markdown(
                            f"- **{src['title']}** _(Session: {src['session']})_ — [{src['source_url']}]({src['source_url']})"
                        )

        st.session_state["rag_messages"].append(
            {
                "role": "assistant",
                "content": res["answer"],
                "sources": res.get("sources", []),
            }
        )

    if st.session_state["rag_messages"]:
        if st.button("🗑️ Clear AI Chat History"):
            st.session_state["rag_messages"] = []
            st.rerun()


def render_coverage_tab(departments: List[Dict[str, Any]]) -> None:
    st.subheader("📊 Official Dataset Coverage & Transparency Report")
    cov = get_global_policy("coverage_report", DEFAULT_DB_PATH) or {}
    missing = get_global_policy("missing_information_report", DEFAULT_DB_PATH) or []

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Departments", cov.get("total_departments_found", len(departments)))
    c2.metric("Programmes", cov.get("total_programs_found", 0))
    c3.metric("Eligibility Records", cov.get("total_admission_criteria_records", 0))
    c4.metric("Fee Schedules", cov.get("total_fee_program_schedules", 0))
    c5.metric("Semester Fee Rows", cov.get("total_semester_fee_records", 0))

    st.caption(
        f"Session: **{cov.get('session', 'Fall 2026 / 2026-2027')}** | "
        f"Report Generated: **{cov.get('generated_date', '')}** | "
        f"Source Domain: `https://uol.edu.pk/`"
    )

    st.markdown("#### All Verified UOL Departments Directory")
    dept_df = pd.DataFrame(
        [
            {
                "Department": d["department_name"],
                "Short": d.get("short_name", ""),
                "Faculty": d["faculty_name"],
                "Programmes": d.get("programs_count", 0),
                "Eligibility": "✅" if d.get("has_admission_criteria") else "⚠️ Partial",
                "Fee Schedule": "✅" if d.get("has_fee_structure") else "⚠️ Unavailable",
                "Merit Slabs": "✅" if d.get("has_merit_scholarship") else "⚠️ Policy/Excl.",
                "Status": d.get("availability_status", ""),
            }
            for d in departments
        ]
    )
    st.dataframe(dept_df, width="stretch", hide_index=True)

    if missing:
        st.markdown("#### Explicitly Marked Partial / Unavailable Items (Zero Fabrication Policy)")
        for item in missing:
            with st.expander(f"⚠️ {item['department_name']}", expanded=False):
                st.markdown("**Missing / Unitemized Official Fields:**")
                for mf in item.get("missing_fields", []):
                    st.markdown(f"- {mf}")
                st.markdown(f"**Verified Reason:** {item.get('reason', '')}")
                st.info(item.get("official_note", UNAVAILABLE_MSG))


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------
def main() -> None:
    _inject_custom_css()
    searcher, departments = load_resources()
    dept_names = [d["department_name"] for d in departments]

    if "selected_department" not in st.session_state:
        st.session_state["selected_department"] = dept_names[0]

    # Sidebar: Logo, Quick Browse & Session Metadata
    with st.sidebar:
        logo_bytes = load_resized_logo(LOGO_PATH)
        if logo_bytes:
            st.image(logo_bytes, width="stretch")
        st.markdown("### 🎓 UOL Admission Guide")
        st.caption("Official Session: **Fall 2026 / 2026-2027**  \nSource: [uol.edu.pk/admissions](https://uol.edu.pk/admissions/)")
        st.divider()

        faculties = ["All Faculties"] + sorted({d["faculty_name"] for d in departments})
        chosen_faculty = st.selectbox("Filter by Faculty", faculties)
        filtered_depts = (
            [d["department_name"] for d in departments if d["faculty_name"] == chosen_faculty]
            if chosen_faculty != "All Faculties"
            else dept_names
        )

        current_idx = (
            filtered_depts.index(st.session_state["selected_department"])
            if st.session_state["selected_department"] in filtered_depts
            else 0
        )
        st.session_state["sidebar_dept_select"] = filtered_depts[current_idx]
        st.selectbox(
            "Browse Department Directly",
            filtered_depts,
            key="sidebar_dept_select",
            on_change=_on_sidebar_dept_change,
        )

        st.divider()
        st.markdown("**Quick Popular Departments**")
        quick_picks = [
            ("CS & IT", "Department of Computer Science & Information Technology"),
            ("Artificial Intelligence", "Department of Artificial Intelligence"),
            ("Software Eng.", "Department of Software Engineering"),
            ("Electrical Eng.", "Department of Electrical Engineering"),
            ("Business (LBS)", "Lahore Business School"),
            ("Pharmacy", "Department of Pharmacy"),
            ("Physical Therapy", "University Institute of Physical Therapy"),
            ("Law (LLB)", "M.A. Raoof College of Law"),
        ]
        q1, q2 = st.columns(2)
        for i, (label, target) in enumerate(quick_picks):
            if target in dept_names:
                col = q1 if i % 2 == 0 else q2
                col.button(label, key=f"qp_{i}", on_click=_select_department, args=(target,), width="stretch")

    # Top Hero Banner
    st.markdown(
        """
        <div class="uol-hero">
            <h1>University of Lahore — AI Admission &amp; Scholarship Guidance System</h1>
            <p>Enter a department name, abbreviation (e.g. CS, AI, DPT, LBS, Pharm-D), or degree title. Supports automatic spelling correction.</p>
            <div>
                <span class="uol-badge">Official Source: uol.edu.pk</span>
                <span class="uol-badge">Session: Fall 2026 / 2026-2027</span>
                <span class="uol-badge">48 Verified Departments</span>
                <span class="uol-badge">AI / RAG Grounded</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Single-input Department Search Bar (Student ONLY enters a department name)
    search_col, clear_col = st.columns([5, 1])
    with search_col:
        query = st.text_input(
            "Enter UOL Department Name (e.g., Artificial Intelligence, CS, Compter Scince, DPT, LBS, Pharmacy)",
            placeholder="Type a department name, abbreviation, or programme (spelling mistakes are automatically corrected)...",
            key="dept_query_input",
        )
    with clear_col:
        st.markdown("<div style='height:1.72rem'></div>", unsafe_allow_html=True)
        st.button("Reset Search", on_click=_reset_search, width="stretch")

    if query.strip():
        candidates = searcher.search(query.strip(), top_k=4)
        if candidates:
            top = candidates[0]
            if st.session_state.get("last_applied_query") != query.strip():
                st.session_state["selected_department"] = top.department_name
                st.session_state["last_applied_query"] = query.strip()

            # Show spelling correction / candidate suggestions if not a 100% exact string match
            if top.score < 99.9 or query.strip().lower() != top.department_name.lower():
                st.success(
                    f"Matched **'{query.strip()}'** → **{top.department_name}** "
                    f"(Confidence: {top.score:.1f}% — {top.match_reason})"
                )
            if len(candidates) > 1 and top.score < 99.9:
                st.caption("Other close UOL department matches (click to switch):")
                cand_cols = st.columns(min(4, len(candidates)))
                for idx, cand in enumerate(candidates):
                    btn_label = f"{cand.department_name} ({cand.score:.0f}%)"
                    cand_cols[idx].button(
                        btn_label,
                        key=f"cand_{idx}_{cand.department_name}",
                        on_click=_select_department,
                        args=(cand.department_name,),
                        width="stretch",
                    )
        else:
            st.warning(UNAVAILABLE_MSG)

    selected_dept = st.session_state["selected_department"]
    bundle = get_department_bundle(selected_dept, DEFAULT_DB_PATH)
    if not bundle:
        st.error(UNAVAILABLE_MSG)
        return

    render_department_header(bundle)

    main_tab, ai_tab, coverage_tab = st.tabs(
        [
            "📋 Complete Department Guidance (All 7 Sections)",
            "🤖 AI Admission & Scholarship Assistant",
            "📊 Data Coverage & All Departments",
        ]
    )

    with main_tab:
        render_section_1_programs(bundle)
        render_section_2_and_3_eligibility_and_entry_test(bundle)
        render_section_4_scholarships(bundle)
        render_section_5_fees(bundle)
        render_section_6_and_7_docs_and_procedure(bundle)

    with ai_tab:
        render_ai_rag_tab(selected_dept)

    with coverage_tab:
        render_coverage_tab(departments)


if __name__ == "__main__":
    main()
