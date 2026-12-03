"""
Official University of Lahore (UOL) Web Scraper & Source Registry.

Fetches ONLY from official *.uol.edu.pk domains:
- https://uol.edu.pk/admissions/
- https://uol.edu.pk/faculties-dept/
- https://uol.edu.pk/osa/financial-assistance/
- https://uol.edu.pk/sports-facilities/
- https://uol.edu.pk/UOL-Prospectus-2026-27.pdf
- Official Fall 2026 / 2026-27 Admission Guide & Fee Structure PDFs
- Official Scholarships & Financial Assistance Handbook (FA-handbook.pdf & Scholarship-Flyer-2.pdf)
"""

from __future__ import annotations

import os
import re
import ssl
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from typing import Dict, List, Tuple

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
SSL_CTX = ssl.create_default_context()

OFFICIAL_PAGES = {
    "admissions": "https://uol.edu.pk/admissions/",
    "faculties_dept": "https://uol.edu.pk/faculties-dept/",
    "academics": "https://uol.edu.pk/academics/",
    "financial_assistance": "https://uol.edu.pk/osa/financial-assistance/",
    "osa": "https://uol.edu.pk/osa/",
    "sports_facilities": "https://uol.edu.pk/sports-facilities/",
    "merit_list": "https://uol.edu.pk/merit-list/",
    "international_qualifications": "https://iq.uol.edu.pk/",
    "medicine_dentistry": "https://uol.edu.pk/faculty-of-medicine-dentistry/",
}

KEY_POLICY_PDFS = {
    "prospectus_2026_27": "https://uol.edu.pk/UOL-Prospectus-2026-27.pdf",
    "fa_handbook_2026": "https://uol.edu.pk/wp-content/uploads/2026/06/FA-handbook.pdf",
    "scholarship_handbook_2026": "https://uol.edu.pk/wp-content/uploads/2026/06/Scholarships-and-Financial-Assistance-Handbook.pdf",
    "scholarship_flyer_fall_2026": "https://uol.edu.pk/wp-content/uploads/2026/09/Scholarship-Flyer-2.pdf",
    "high_achievers_flyer": "https://uol.edu.pk/wp-content/uploads/2025/12/Scholarship-Post-New.pdf",
    "student_handbook": "https://uol.edu.pk/wp-content/uploads/2025/06/Student-Handbook-2024_compressed.pdf",
}

# Canonical mapping of every UOL Faculty -> Departments -> official webpage, Admission Guide PDF, Fee Structure PDF
DEPARTMENT_MANIFEST: List[Dict[str, str]] = [
    # 1. Faculty of Information Technology
    {
        "department_name": "Department of Computer Science & Information Technology",
        "short_name": "CS & IT",
        "faculty_name": "Faculty of Information Technology",
        "official_url": "https://cs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Computer-Science.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/CSIT.pdf",
        "admission_pdf_file": "2026_Department-of-Computer-Science.pdf",
        "fee_pdf_file": "2026_CSIT.pdf",
    },
    {
        "department_name": "Department of Software Engineering",
        "short_name": "SE",
        "faculty_name": "Faculty of Information Technology",
        "official_url": "https://se.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Software-Engineering.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/SE.pdf",
        "admission_pdf_file": "2026_Department-of-Software-Engineering.pdf",
        "fee_pdf_file": "2026_SE.pdf",
    },
    {
        "department_name": "Department of Artificial Intelligence",
        "short_name": "AI",
        "faculty_name": "Faculty of Information Technology",
        "official_url": "https://ai.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-Artificial-Intelligence.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/AI.pdf",
        "admission_pdf_file": "2026_Department-Artificial-Intelligence.pdf",
        "fee_pdf_file": "2026_AI.pdf",
    },
    {
        "department_name": "Department of Intelligent Systems",
        "short_name": "IS",
        "faculty_name": "Faculty of Information Technology",
        "official_url": "https://is.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Intelligent-Systems.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Embedded.pdf",
        "admission_pdf_file": "2026_Department-of-Intelligent-Systems.pdf",
        "fee_pdf_file": "2026_Embedded.pdf",
    },
    # 2. Faculty of Engineering & Technology
    {
        "department_name": "Department of Electrical Engineering",
        "short_name": "EE",
        "faculty_name": "Faculty of Engineering & Technology",
        "official_url": "https://ee.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Electrical-Engineering.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/EE.pdf",
        "admission_pdf_file": "2026_Department-of-Electrical-Engineering.pdf",
        "fee_pdf_file": "2026_EE.pdf",
    },
    {
        "department_name": "Department of Mechanical Engineering",
        "short_name": "ME",
        "faculty_name": "Faculty of Engineering & Technology",
        "official_url": "https://me.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/07/Department-of-Mechanical-Engineering.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/ME.pdf",
        "admission_pdf_file": "2026_Department-of-Mechanical-Engineering.pdf",
        "fee_pdf_file": "2026_ME.pdf",
    },
    {
        "department_name": "Department of Civil Engineering",
        "short_name": "CE",
        "faculty_name": "Faculty of Engineering & Technology",
        "official_url": "https://ce.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Civil-Engineering.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/CE.pdf",
        "admission_pdf_file": "2026_Department-of-Civil-Engineering.pdf",
        "fee_pdf_file": "2026_CE.pdf",
    },
    {
        "department_name": "Department of Computer Engineering",
        "short_name": "CompE",
        "faculty_name": "Faculty of Engineering & Technology",
        "official_url": "https://dce.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Computer-Engineering.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Comp-Eng.pdf",
        "admission_pdf_file": "2026_Department-of-Computer-Engineering.pdf",
        "fee_pdf_file": "2026_Comp-Eng.pdf",
    },
    {
        "department_name": "Department of Technology",
        "short_name": "Technology",
        "faculty_name": "Faculty of Engineering & Technology",
        "official_url": "https://tech.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Technology.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Technology-1.pdf",
        "admission_pdf_file": "2026_Department-of-Technology.pdf",
        "fee_pdf_file": "2026_Technology-1.pdf",
    },
    # 3. Faculty of Sciences
    {
        "department_name": "Institute of Molecular Biology & Biotechnology",
        "short_name": "IMBB",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://imbb.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Institute-of-Molecular-Biology-Biotechnology.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/IMBB.pdf",
        "admission_pdf_file": "2026_Institute-of-Molecular-Biology-Biotechnology.pdf",
        "fee_pdf_file": "2026_IMBB.pdf",
    },
    {
        "department_name": "Department of Physics",
        "short_name": "Physics",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://phys.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Physics-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Physics-1.pdf",
        "admission_pdf_file": "2026_Department-of-Physics-1.pdf",
        "fee_pdf_file": "2026_Physics-1.pdf",
    },
    {
        "department_name": "Department of Chemistry",
        "short_name": "Chemistry",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://chem.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/Department-of-Chemistry.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/08/Fee-Structure-Chemistry-Fall-2026.pdf",
        "admission_pdf_file": "2026_Department-of-Chemistry.pdf",
        "fee_pdf_file": "2026_Fee-Structure-Chemistry-Fall-2026.pdf",
    },
    {
        "department_name": "Department of Environmental Sciences",
        "short_name": "Environmental Sciences",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://envs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Environment-Sciences.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Enviro-Science.pdf",
        "admission_pdf_file": "2026_Department-of-Environment-Sciences.pdf",
        "fee_pdf_file": "2026_Enviro-Science.pdf",
    },
    {
        "department_name": "Department of Mathematics & Statistics",
        "short_name": "Math & Stats",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://math.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Mathematics-and-Statistics-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Math-1.pdf",
        "admission_pdf_file": "2026_Department-of-Mathematics-and-Statistics-1.pdf",
        "fee_pdf_file": "2026_Math-1.pdf",
    },
    {
        "department_name": "School of Pain and Regenerative Medicine",
        "short_name": "SPRM",
        "faculty_name": "Faculty of Sciences",
        "official_url": "https://sprm.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/School-of-Pain-Regenerative-Medicine-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/SPRM.pdf",
        "admission_pdf_file": "2026_School-of-Pain-Regenerative-Medicine-1.pdf",
        "fee_pdf_file": "2026_SPRM.pdf",
    },
    # 4. Faculty of Management Sciences
    {
        "department_name": "Lahore Business School",
        "short_name": "LBS",
        "faculty_name": "Faculty of Management Sciences",
        "official_url": "https://lbs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/LAHORE-BUSINESS-SCHOOL.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/LBS-1.pdf",
        "admission_pdf_file": "2026_LAHORE-BUSINESS-SCHOOL.pdf",
        "fee_pdf_file": "2026_LBS-1.pdf",
    },
    {
        "department_name": "School of Accountancy & Finance",
        "short_name": "SAF",
        "faculty_name": "Faculty of Management Sciences",
        "official_url": "https://uol.edu.pk/admissions/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/School-of-Accountancy-and-Finance.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Accountancy-Finance.pdf",
        "admission_pdf_file": "2026_School-of-Accountancy-and-Finance.pdf",
        "fee_pdf_file": "2026_Accountancy-Finance.pdf",
    },
    {
        "department_name": "Department of Economics",
        "short_name": "Economics",
        "faculty_name": "Faculty of Management Sciences",
        "official_url": "https://econ.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Economics-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Economics-1.pdf",
        "admission_pdf_file": "2026_Department-of-Economics-1.pdf",
        "fee_pdf_file": "2026_Economics-1.pdf",
    },
    {
        "department_name": "Lahore School of Aviation",
        "short_name": "LSA / Aviation",
        "faculty_name": "Faculty of Management Sciences",
        "official_url": "https://lsa.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Lahore-School-of-Aviation.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Aviation.pdf",
        "admission_pdf_file": "2026_Lahore-School-of-Aviation.pdf",
        "fee_pdf_file": "2026_Aviation.pdf",
    },
    {
        "department_name": "Department of Information Management",
        "short_name": "DOIM",
        "faculty_name": "Faculty of Management Sciences",
        "official_url": "https://doim.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DEPARTMENT-OF-INFORMATION-MANAGEMENT-DOIM.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Info-Mang.pdf",
        "admission_pdf_file": "2026_DEPARTMENT-OF-INFORMATION-MANAGEMENT-DOIM.pdf",
        "fee_pdf_file": "2026_Info-Mang.pdf",
    },
    # 5. Faculty of Social Sciences
    {
        "department_name": "Lahore School of Behavioural Sciences",
        "short_name": "LSBS / Psychology",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://lsbs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Lahore-School-of-Behavioural-Sciences-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/LSBS.pdf",
        "admission_pdf_file": "2026_Lahore-School-of-Behavioural-Sciences-1.pdf",
        "fee_pdf_file": "2026_LSBS.pdf",
    },
    {
        "department_name": "School of Integrated Social Sciences",
        "short_name": "SISS",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://siss.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/08/School-of-Integrated-Social-Sciences.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/08/Fee-Structure-Fall-2026-SISS.pdf",
        "admission_pdf_file": "2026_School-of-Integrated-Social-Sciences.pdf",
        "fee_pdf_file": "2026_Fee-Structure-Fall-2026-SISS.pdf",
    },
    {
        "department_name": "Department of Islamic Studies",
        "short_name": "Islamic Studies",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://islamic.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Islamic-Studies-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Islamic-Studies.pdf",
        "admission_pdf_file": "2026_Department-of-Islamic-Studies-1.pdf",
        "fee_pdf_file": "2026_Islamic-Studies.pdf",
    },
    {
        "department_name": "Department of Education",
        "short_name": "Education",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://ed.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Education-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Education.pdf",
        "admission_pdf_file": "2026_Department-of-Education-1.pdf",
        "fee_pdf_file": "2026_Education.pdf",
    },
    {
        "department_name": "Department of Sociology",
        "short_name": "Sociology",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://soc.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Sociology.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Sociology.pdf",
        "admission_pdf_file": "2026_Department-of-Sociology.pdf",
        "fee_pdf_file": "2026_Sociology.pdf",
    },
    {
        "department_name": "Department of Criminology",
        "short_name": "Criminology",
        "faculty_name": "Faculty of Social Sciences",
        "official_url": "https://uol.edu.pk/department-of-criminology-6/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Criminology.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Criminology.pdf",
        "admission_pdf_file": "2026_Department-of-Criminology.pdf",
        "fee_pdf_file": "2026_Criminology.pdf",
    },
    # 6. Faculty of Allied Health Sciences
    {
        "department_name": "University Institute of Physical Therapy",
        "short_name": "UIPT / DPT",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://uipt.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/Physical-Therapy-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/UIPT.pdf",
        "admission_pdf_file": "2026_Physical-Therapy-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIPT.pdf",
    },
    {
        "department_name": "University Institute of Radiological Sciences & Medical Imaging Technology",
        "short_name": "UIRSMIT",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://rsmi.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/Radiological-Sciences-Medical-Imaging-Technology-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/UIRSMIT-Fee-Structure-Fall-2026.pdf",
        "admission_pdf_file": "2026_Radiological-Sciences-Medical-Imaging-Technology-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIRSMIT-Fee-Structure-Fall-2026.pdf",
    },
    {
        "department_name": "University Institute of Diet & Nutritional Sciences",
        "short_name": "UIDNS",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://dnsc.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/University-Institute-of-Diet-Nutritional-Sciences-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/UIDNS.pdf",
        "admission_pdf_file": "2026_University-Institute-of-Diet-Nutritional-Sciences-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIDNS.pdf",
    },
    {
        "department_name": "University Institute of Food Science & Technology",
        "short_name": "UIFST",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://uifst.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/University-Institute-of-Food-Science-Technology-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/UIFST.pdf",
        "admission_pdf_file": "2026_University-Institute-of-Food-Science-Technology-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIFST.pdf",
    },
    {
        "department_name": "University Institute of Medical Lab Technology",
        "short_name": "UIMLT",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://mlt.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/University-Institute-of-Medical-Lab-Technology-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/UIMLT.pdf",
        "admission_pdf_file": "2026_University-Institute-of-Medical-Lab-Technology-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIMLT.pdf",
    },
    {
        "department_name": "University Institute of Public Health",
        "short_name": "UIPH",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://pbh.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/Public-Health-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/09/UIPH-Fee-Structure-Fall-2026.pdf",
        "admission_pdf_file": "2026_Public-Health-Fall-2026.pdf",
        "fee_pdf_file": "2026_UIPH-Fee-Structure-Fall-2026.pdf",
    },
    {
        "department_name": "Department of Health Professional Technologies",
        "short_name": "DHPT",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://dhpt.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Health-Professional-Technologies-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DHPT.pdf",
        "admission_pdf_file": "2026_Department-of-Health-Professional-Technologies-Fall-2026.pdf",
        "fee_pdf_file": "2026_DHPT.pdf",
    },
    {
        "department_name": "Department of Optometry & Vision Sciences",
        "short_name": "DOVS",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://dovs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Optometry-Vision-Sciences-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DOVS.pdf",
        "admission_pdf_file": "2026_Department-of-Optometry-Vision-Sciences-Fall-2026.pdf",
        "fee_pdf_file": "2026_DOVS.pdf",
    },
    {
        "department_name": "Department of Emerging Allied Health Technologies",
        "short_name": "DEAHT",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://eaht.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Emerging-Allied-Health-Technologies-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DEAHT.pdf",
        "admission_pdf_file": "2026_Department-of-Emerging-Allied-Health-Technologies-Fall-2026.pdf",
        "fee_pdf_file": "2026_DEAHT.pdf",
    },
    {
        "department_name": "Department of Rehabilitation Sciences",
        "short_name": "DRS",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://drs.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Rehabilitation-Sciences-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DRS.pdf",
        "admission_pdf_file": "2026_Department-of-Rehabilitation-Sciences-Fall-2026.pdf",
        "fee_pdf_file": "2026_DRS.pdf",
    },
    {
        "department_name": "Lahore School of Nursing",
        "short_name": "LSN / Nursing",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://lsn.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/07/Lahore-School-of-Nursing-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/07/LSN-fee.pdf",
        "admission_pdf_file": "2026_Lahore-School-of-Nursing-2026.pdf",
        "fee_pdf_file": "2026_LSN-fee.pdf",
    },
    {
        "department_name": "Department of Audiology",
        "short_name": "DOA / Audiology",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://doa.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Audiology-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DOA.pdf",
        "admission_pdf_file": "2026_Department-of-Audiology-Fall-2026.pdf",
        "fee_pdf_file": "2026_DOA.pdf",
    },
    {
        "department_name": "Department of Sports Sciences and Physical Education",
        "short_name": "DSS / Sports Sciences",
        "faculty_name": "Faculty of Allied Health Sciences",
        "official_url": "https://sps.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Sports-Sciences-Fall-2026.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/DSS.pdf",
        "admission_pdf_file": "2026_Department-of-Sports-Sciences-Fall-2026.pdf",
        "fee_pdf_file": "2026_DSS.pdf",
    },
    # 7. Faculty of Pharmacy
    {
        "department_name": "Department of Pharmacy",
        "short_name": "Pharmacy",
        "faculty_name": "Faculty of Pharmacy",
        "official_url": "https://pharm.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Pharmacy.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Pharmacy.pdf",
        "admission_pdf_file": "2026_Department-of-Pharmacy.pdf",
        "fee_pdf_file": "2026_Pharmacy.pdf",
    },
    # 8. Faculty of Law
    {
        "department_name": "M.A. Raoof College of Law",
        "short_name": "Law",
        "faculty_name": "Faculty of Law",
        "official_url": "https://law.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/M.A-Raoof-College-of-Law.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/LAW.pdf",
        "admission_pdf_file": "2026_M.A-Raoof-College-of-Law.pdf",
        "fee_pdf_file": "2026_LAW.pdf",
    },
    # 9. Faculty of Languages & Literature
    {
        "department_name": "Department of English Language & Literature",
        "short_name": "ELL / English",
        "faculty_name": "Faculty of Languages & Literature",
        "official_url": "https://ell.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-English-Language-Literature.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/English.pdf",
        "admission_pdf_file": "2026_Department-of-English-Language-Literature.pdf",
        "fee_pdf_file": "2026_English.pdf",
    },
    {
        "department_name": "Department of Urdu",
        "short_name": "Urdu",
        "faculty_name": "Faculty of Languages & Literature",
        "official_url": "https://urdu.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Department-of-Urdu.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/URDU.pdf",
        "admission_pdf_file": "2026_Department-of-Urdu.pdf",
        "fee_pdf_file": "2026_URDU.pdf",
    },
    # 10. Faculty of Arts & Architecture
    {
        "department_name": "School of Architecture",
        "short_name": "SOA / Architecture",
        "faculty_name": "Faculty of Arts & Architecture",
        "official_url": "https://arch.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/School-Of-Architecture-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/Architecture.pdf",
        "admission_pdf_file": "2026_School-Of-Architecture-1.pdf",
        "fee_pdf_file": "2026_Architecture.pdf",
    },
    {
        "department_name": "School of Creative Arts",
        "short_name": "SOCA",
        "faculty_name": "Faculty of Arts & Architecture",
        "official_url": "https://soca.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/School-of-Creative-arts-1.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/SOCA.pdf",
        "admission_pdf_file": "2026_School-of-Creative-arts-1.pdf",
        "fee_pdf_file": "2026_SOCA.pdf",
    },
    {
        "department_name": "School of Fashion & Textiles",
        "short_name": "SOFT",
        "faculty_name": "Faculty of Arts & Architecture",
        "official_url": "https://soft.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/School-of-Fashion-Textile.pdf",
        "fee_pdf_url": "https://uol.edu.pk/wp-content/uploads/2026/06/SOFT.pdf",
        "admission_pdf_file": "2026_School-of-Fashion-Textile.pdf",
        "fee_pdf_file": "2026_SOFT.pdf",
    },
    # 11. Faculty of Medicine & Dentistry & International Qualifications (prospectus-backed; fee/guide PDFs not published on main admissions page)
    {
        "department_name": "University College of Medicine and Dentistry",
        "short_name": "UCMD / MBBS & BDS",
        "faculty_name": "Faculty of Medicine & Dentistry",
        "official_url": "https://uol.edu.pk/faculty-of-medicine-dentistry/",
        "admission_pdf_url": "https://uol.edu.pk/UOL-Prospectus-2026-27.pdf",
        "fee_pdf_url": "",
        "admission_pdf_file": "root_UOL-Prospectus-2026-27.pdf",
        "fee_pdf_file": "",
    },
    {
        "department_name": "Department of International Qualifications",
        "short_name": "IQ / Plymouth UK",
        "faculty_name": "International Qualifications",
        "official_url": "https://iq.uol.edu.pk/",
        "admission_pdf_url": "https://uol.edu.pk/UOL-Prospectus-2026-27.pdf",
        "fee_pdf_url": "",
        "admission_pdf_file": "root_UOL-Prospectus-2026-27.pdf",
        "fee_pdf_file": "",
    },
]


def fetch_url(url: str, timeout: int = 45) -> bytes:
    """Download raw bytes from an official UOL URL."""
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def sync_official_pdfs(raw_pdf_dir: str, force: bool = False) -> Dict[str, str]:
    """Ensure all official 2026-27 PDFs in the manifest are cached locally."""
    os.makedirs(raw_pdf_dir, exist_ok=True)
    jobs: List[Tuple[str, str]] = []

    for key, url in KEY_POLICY_PDFS.items():
        tag = "2026_" if "/2026/" in url else ("2025_" if "/2025/" in url else "root_")
        fname = tag + os.path.basename(url)
        jobs.append((url, os.path.join(raw_pdf_dir, fname)))

    for dept in DEPARTMENT_MANIFEST:
        if dept["admission_pdf_url"] and dept["admission_pdf_file"]:
            jobs.append((dept["admission_pdf_url"], os.path.join(raw_pdf_dir, dept["admission_pdf_file"])))
        if dept["fee_pdf_url"] and dept["fee_pdf_file"]:
            jobs.append((dept["fee_pdf_url"], os.path.join(raw_pdf_dir, dept["fee_pdf_file"])))

    # Deduplicate by dest path
    unique_jobs = {dest: url for url, dest in jobs}
    status_map: Dict[str, str] = {}

    def _download(dest: str, url: str) -> Tuple[str, str]:
        if not force and os.path.exists(dest) and os.path.getsize(dest) > 500:
            return dest, "cached"
        try:
            data = fetch_url(url, timeout=90)
            with open(dest, "wb") as f:
                f.write(data)
            return dest, f"downloaded ({len(data)} bytes)"
        except Exception as exc:
            return dest, f"error: {exc}"

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_download, dest, url) for dest, url in unique_jobs.items()]
        for fut in as_completed(futs):
            dest, st = fut.result()
            status_map[os.path.basename(dest)] = st

    return status_map


def scrape_admissions_overview() -> Dict[str, str]:
    """Fetch official admissions page overview text and last verified date."""
    html = fetch_url(OFFICIAL_PAGES["admissions"]).decode("utf-8", "ignore")
    clean = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", "\n", clean)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if len(line) > 2]
    return {
        "source_url": OFFICIAL_PAGES["admissions"],
        "verified_date": date.today().isoformat(),
        "text": "\n".join(lines),
    }


if __name__ == "__main__":
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw_dir = os.path.join(base, "data", "raw_pdfs")
    res = sync_official_pdfs(raw_dir)
    print(f"Synced {len(res)} official PDFs. Errors: {[k for k, v in res.items() if v.startswith('error')]}")
