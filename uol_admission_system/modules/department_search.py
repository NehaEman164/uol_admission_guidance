"""
Intelligent Department Search Engine (NLP + Fuzzy Matching + Alias & Program Resolution).

Supports:
- Exact department names (e.g., "Department of Artificial Intelligence")
- Short names / abbreviations / acronyms ("AI", "CS", "SE", "EE", "CE", "ME", "DPT", "LBS", "LSBS", "IMBB", "UCMD", "Pharm-D", "BBA")
- Spelling mistakes ("Artifical Inteligence", "Compter Scince", "Softwre Enginering", "Biotchnology", "Psycology")
- Degree / subject queries ("Data Science", "Cyber Security", "Robotics", "Nursing", "Mass Communication", "Fashion Design", "MBBS", "LLB")

Always resolves ONLY to UOL departments—never asks for personal student marks, income, or sports details.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

try:
    from rapidfuzz import fuzz
except ImportError:
    class _PurePythonFuzz:
        """Pure-Python fallback for rapidfuzz.fuzz using difflib."""

        @staticmethod
        def _ratio(a: str, b: str) -> float:
            if not a or not b:
                return 0.0
            return SequenceMatcher(None, a, b).ratio() * 100.0

        @classmethod
        def WRatio(cls, a: str, b: str) -> float:
            a, b = a.strip(), b.strip()
            if not a or not b:
                return 0.0
            base = cls._ratio(a, b)
            t_set = cls.token_set_ratio(a, b)
            short, long = (a, b) if len(a) <= len(b) else (b, a)
            partial = 0.0
            if len(short) >= 3:
                if short in long:
                    partial = 90.0
                else:
                    # Sliding window partial similarity
                    m = len(short)
                    best = max(
                        SequenceMatcher(None, short, long[i : i + m]).ratio()
                        for i in range(0, max(1, len(long) - m + 1))
                    )
                    partial = best * 95.0
            return max(base, t_set * 0.95, partial)

        @classmethod
        def token_set_ratio(cls, a: str, b: str) -> float:
            ta = set(re.findall(r"\w+", a.lower()))
            tb = set(re.findall(r"\w+", b.lower()))
            if not ta or not tb:
                return 0.0
            inter = sorted(ta & tb)
            diff_a = sorted(ta - tb)
            diff_b = sorted(tb - ta)
            s_inter = " ".join(inter)
            s_a = " ".join(inter + diff_a)
            s_b = " ".join(inter + diff_b)
            scores = [cls._ratio(s_a, s_b)]
            if s_inter:
                scores.extend([cls._ratio(s_inter, s_a), cls._ratio(s_inter, s_b)])
            return max(scores)

    fuzz = _PurePythonFuzz()  # type: ignore

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from modules.database_manager import DEFAULT_DB_PATH, get_all_departments


# Curated official UOL abbreviations, acronyms, and common student search terms -> canonical department name
ALIASES: Dict[str, str] = {
    "cs": "Department of Computer Science & Information Technology",
    "csit": "Department of Computer Science & Information Technology",
    "cs & it": "Department of Computer Science & Information Technology",
    "computer science": "Department of Computer Science & Information Technology",
    "cyber security": "Department of Computer Science & Information Technology",
    "cybersecurity": "Department of Computer Science & Information Technology",
    "bscs": "Department of Computer Science & Information Technology",
    "se": "Department of Software Engineering",
    "bsse": "Department of Software Engineering",
    "software engineering": "Department of Software Engineering",
    "ai": "Department of Artificial Intelligence",
    "bsai": "Department of Artificial Intelligence",
    "artificial intelligence": "Department of Artificial Intelligence",
    "data science": "Department of Artificial Intelligence",
    "bsds": "Department of Artificial Intelligence",
    "is": "Department of Intelligent Systems",
    "intelligent systems": "Department of Intelligent Systems",
    "embedded systems": "Department of Intelligent Systems",
    "robotics": "Department of Intelligent Systems",
    "ee": "Department of Electrical Engineering",
    "bsee": "Department of Electrical Engineering",
    "electrical engineering": "Department of Electrical Engineering",
    "me": "Department of Mechanical Engineering",
    "bsme": "Department of Mechanical Engineering",
    "mechanical engineering": "Department of Mechanical Engineering",
    "ce": "Department of Civil Engineering",
    "bsce": "Department of Civil Engineering",
    "civil engineering": "Department of Civil Engineering",
    "robotic construction": "Department of Civil Engineering",
    "compe": "Department of Computer Engineering",
    "comp eng": "Department of Computer Engineering",
    "computer engineering": "Department of Computer Engineering",
    "technology": "Department of Technology",
    "engineering technology": "Department of Technology",
    "biotechnology": "Institute of Molecular Biology & Biotechnology",
    "biotech": "Institute of Molecular Biology & Biotechnology",
    "imbb": "Institute of Molecular Biology & Biotechnology",
    "molecular biology": "Institute of Molecular Biology & Biotechnology",
    "microbiology": "Institute of Molecular Biology & Biotechnology",
    "biochemistry": "Institute of Molecular Biology & Biotechnology",
    "zoology": "Institute of Molecular Biology & Biotechnology",
    "botany": "Institute of Molecular Biology & Biotechnology",
    "bioinformatics": "Institute of Molecular Biology & Biotechnology",
    "forensic science": "Institute of Molecular Biology & Biotechnology",
    "physics": "Department of Physics",
    "chemistry": "Department of Chemistry",
    "environmental science": "Department of Environmental Sciences",
    "environmental sciences": "Department of Environmental Sciences",
    "math": "Department of Mathematics & Statistics",
    "maths": "Department of Mathematics & Statistics",
    "mathematics": "Department of Mathematics & Statistics",
    "statistics": "Department of Mathematics & Statistics",
    "sprm": "School of Pain and Regenerative Medicine",
    "regenerative medicine": "School of Pain and Regenerative Medicine",
    "lbs": "Lahore Business School",
    "bba": "Lahore Business School",
    "mba": "Lahore Business School",
    "business": "Lahore Business School",
    "business administration": "Lahore Business School",
    "saf": "School of Accountancy & Finance",
    "accounting": "School of Accountancy & Finance",
    "accounting and finance": "School of Accountancy & Finance",
    "bcom": "School of Accountancy & Finance",
    "b.com": "School of Accountancy & Finance",
    "economics": "Department of Economics",
    "aviation": "Lahore School of Aviation",
    "lsa": "Lahore School of Aviation",
    "doim": "Department of Information Management",
    "information management": "Department of Information Management",
    "library science": "Department of Information Management",
    "psychology": "Lahore School of Behavioural Sciences",
    "lsbs": "Lahore School of Behavioural Sciences",
    "behavioural sciences": "Lahore School of Behavioural Sciences",
    "behavioral sciences": "Lahore School of Behavioural Sciences",
    "siss": "School of Integrated Social Sciences",
    "international relations": "School of Integrated Social Sciences",
    "ir": "School of Integrated Social Sciences",
    "political science": "School of Integrated Social Sciences",
    "social sciences": "School of Integrated Social Sciences",
    "islamic studies": "Department of Islamic Studies",
    "islamiat": "Department of Islamic Studies",
    "education": "Department of Education",
    "bed": "Department of Education",
    "b.ed": "Department of Education",
    "sociology": "Department of Sociology",
    "criminology": "Department of Criminology",
    "dpt": "University Institute of Physical Therapy",
    "physical therapy": "University Institute of Physical Therapy",
    "physiotherapy": "University Institute of Physical Therapy",
    "uipt": "University Institute of Physical Therapy",
    "uirsmit": "University Institute of Radiological Sciences & Medical Imaging Technology",
    "radiology": "University Institute of Radiological Sciences & Medical Imaging Technology",
    "medical imaging": "University Institute of Radiological Sciences & Medical Imaging Technology",
    "ultrasound": "University Institute of Radiological Sciences & Medical Imaging Technology",
    "uidns": "University Institute of Diet & Nutritional Sciences",
    "nutrition": "University Institute of Diet & Nutritional Sciences",
    "dietetics": "University Institute of Diet & Nutritional Sciences",
    "hnd": "University Institute of Diet & Nutritional Sciences",
    "uifst": "University Institute of Food Science & Technology",
    "food science": "University Institute of Food Science & Technology",
    "food technology": "University Institute of Food Science & Technology",
    "uimlt": "University Institute of Medical Lab Technology",
    "mlt": "University Institute of Medical Lab Technology",
    "medical lab": "University Institute of Medical Lab Technology",
    "uiph": "University Institute of Public Health",
    "public health": "University Institute of Public Health",
    "dhpt": "Department of Health Professional Technologies",
    "anesthesia": "Department of Health Professional Technologies",
    "dovs": "Department of Optometry & Vision Sciences",
    "optometry": "Department of Optometry & Vision Sciences",
    "vision sciences": "Department of Optometry & Vision Sciences",
    "deaht": "Department of Emerging Allied Health Technologies",
    "cardiac perfusion": "Department of Emerging Allied Health Technologies",
    "drs": "Department of Rehabilitation Sciences",
    "rehabilitation": "Department of Rehabilitation Sciences",
    "speech therapy": "Department of Rehabilitation Sciences",
    "lsn": "Lahore School of Nursing",
    "nursing": "Lahore School of Nursing",
    "bsn": "Lahore School of Nursing",
    "doa": "Department of Audiology",
    "audiology": "Department of Audiology",
    "sports sciences": "Department of Sports Sciences and Physical Education",
    "physical education": "Department of Sports Sciences and Physical Education",
    "dss": "Department of Sports Sciences and Physical Education",
    "pharmacy": "Department of Pharmacy",
    "pharm d": "Department of Pharmacy",
    "pharm-d": "Department of Pharmacy",
    "pharmd": "Department of Pharmacy",
    "law": "M.A. Raoof College of Law",
    "llb": "M.A. Raoof College of Law",
    "english": "Department of English Language & Literature",
    "ell": "Department of English Language & Literature",
    "urdu": "Department of Urdu",
    "architecture": "School of Architecture",
    "interior design": "School of Architecture",
    "soca": "School of Creative Arts",
    "creative arts": "School of Creative Arts",
    "mass communication": "School of Creative Arts",
    "film": "School of Creative Arts",
    "game design": "School of Creative Arts",
    "animation": "School of Creative Arts",
    "soft": "School of Fashion & Textiles",
    "fashion": "School of Fashion & Textiles",
    "fashion design": "School of Fashion & Textiles",
    "textile design": "School of Fashion & Textiles",
    "ucmd": "University College of Medicine and Dentistry",
    "mbbs": "University College of Medicine and Dentistry",
    "bds": "University College of Medicine and Dentistry",
    "medicine": "University College of Medicine and Dentistry",
    "dentistry": "University College of Medicine and Dentistry",
    "iq": "Department of International Qualifications",
    "plymouth": "Department of International Qualifications",
    "international qualifications": "Department of International Qualifications",
}


@dataclass
class SearchCandidate:
    department_name: str
    short_name: str
    faculty_name: str
    score: float
    match_reason: str


class DepartmentSearcher:
    """Hybrid Alias + Fuzzy + Character/Word TF-IDF search engine over UOL departments."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.departments = get_all_departments(db_path)
        self.dept_map = {d["department_name"]: d for d in self.departments}

        # Build searchable corpus document for each department
        self.dept_names: List[str] = []
        self.corpus_texts: List[str] = []
        alias_reverse: Dict[str, List[str]] = {}
        for al, dn in ALIASES.items():
            alias_reverse.setdefault(dn, []).append(al)

        for d in self.departments:
            dn = d["department_name"]
            self.dept_names.append(dn)
            progs = " ".join(d.get("programs_offered", []))
            als = " ".join(alias_reverse.get(dn, []))
            doc = f"{dn} {d.get('short_name', '')} {d['faculty_name']} {als} {progs}"
            self.corpus_texts.append(doc.lower())

        self.word_vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
        self.char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))
        self.word_mat = self.word_vec.fit_transform(self.corpus_texts)
        self.char_mat = self.char_vec.fit_transform(self.corpus_texts)

    @staticmethod
    def _clean(q: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s&.\-]", " ", q.lower())).strip()

    def search(self, query: str, top_k: int = 5) -> List[SearchCandidate]:
        q_clean = self._clean(query)
        if not q_clean:
            return []

        scores: Dict[str, Tuple[float, str]] = {}

        # 1. Exact alias or exact department name check
        if q_clean in ALIASES:
            dn = ALIASES[q_clean]
            if dn in self.dept_map:
                scores[dn] = (100.0, f"Exact match via recognized UOL term '{q_clean}'")

        for dn in self.dept_names:
            dn_low = dn.lower()
            short_body = re.sub(r"^(department of|school of|university institute of|institute of|lahore school of)\s+", "", dn_low).strip()
            if q_clean == dn_low or q_clean == short_body:
                scores[dn] = (100.0, "Exact department name match")

        # 2. Fuzzy + Program + TF-IDF scoring for all departments (handles typos & partial queries)
        q_word = self.word_vec.transform([q_clean])
        q_char = self.char_vec.transform([q_clean])
        w_sims = cosine_similarity(q_word, self.word_mat)[0]
        c_sims = cosine_similarity(q_char, self.char_mat)[0]

        for idx, dn in enumerate(self.dept_names):
            d = self.dept_map[dn]
            dn_low = dn.lower()
            short_body = re.sub(r"^(department of|school of|university institute of|institute of|lahore school of)\s+", "", dn_low).strip()
            short_low = (d.get("short_name") or "").lower()

            f_name = max(
                fuzz.WRatio(q_clean, dn_low),
                fuzz.WRatio(q_clean, short_body),
                fuzz.token_set_ratio(q_clean, short_body),
                fuzz.WRatio(q_clean, short_low) if short_low else 0,
            )
            # Check fuzzy match against aliases for this dept
            f_alias = 0.0
            for al, target in ALIASES.items():
                if target == dn:
                    f_alias = max(f_alias, fuzz.WRatio(q_clean, al))

            # Check program names substring / fuzzy
            prog_hit = 0.0
            matched_prog = ""
            for p in d.get("programs_offered", []):
                p_low = p.lower()
                if q_clean in p_low and len(q_clean) >= 3:
                    prog_hit = max(prog_hit, 90.0)
                    matched_prog = p
                else:
                    r = fuzz.token_set_ratio(q_clean, p_low)
                    if r > prog_hit:
                        prog_hit = r
                        if r >= 75:
                            matched_prog = p

            tfidf_score = (0.55 * float(w_sims[idx]) + 0.45 * float(c_sims[idx])) * 100.0
            combined = max(
                f_name * 0.85 + tfidf_score * 0.15,
                f_alias * 0.90 + tfidf_score * 0.10,
                prog_hit * 0.80 + tfidf_score * 0.20,
            )

            if dn in scores:
                continue

            reason = "Department name similarity"
            if f_alias >= max(f_name, prog_hit) and f_alias >= 70:
                reason = "Matched department alias / abbreviation"
            elif prog_hit > f_name and matched_prog:
                reason = f"Offers matching programme: {matched_prog}"
            elif f_name >= 70:
                reason = "Close spelling / keyword match"

            scores[dn] = (round(min(combined, 99.5), 2), reason)

        ranked = sorted(scores.items(), key=lambda x: x[1][0], reverse=True)
        out: List[SearchCandidate] = []
        for dn, (sc, reason) in ranked[:top_k]:
            d = self.dept_map[dn]
            out.append(
                SearchCandidate(
                    department_name=dn,
                    short_name=d.get("short_name", ""),
                    faculty_name=d["faculty_name"],
                    score=sc,
                    match_reason=reason,
                )
            )
        return out
