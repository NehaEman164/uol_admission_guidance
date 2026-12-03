"""
Automated test suite for UOL AI-Based Admission & Scholarship Guidance System.

Covers:
1. SQLite database initialization and record counts
2. Department search (exact, abbreviations, typos, and program-level queries)
3. Complete and partial/unavailable department bundles (zero fabrication)
4. RAG retrieval & grounded answering
5. Streamlit AppTest UI rendering and search interaction
"""

from __future__ import annotations

import os
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from modules.database_manager import (  # noqa: E402
    DEFAULT_DB_PATH,
    get_all_departments,
    get_department_bundle,
    init_and_populate_db,
)
from modules.department_search import DepartmentSearcher  # noqa: E402
from modules.rag_engine import UNAVAILABLE_MSG, answer_question, retrieve_relevant_chunks  # noqa: E402


class TestUOLAdmissionSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.exists(DEFAULT_DB_PATH):
            init_and_populate_db()
        cls.searcher = DepartmentSearcher(DEFAULT_DB_PATH)
        cls.departments = get_all_departments(DEFAULT_DB_PATH)

    def test_database_populated_with_verified_counts(self) -> None:
        self.assertEqual(len(self.departments), 48)
        bundle = get_department_bundle("Department of Computer Science & Information Technology")
        self.assertIsNotNone(bundle)
        assert bundle is not None
        self.assertGreaterEqual(len(bundle["admission_criteria"]), 5)
        self.assertGreaterEqual(len(bundle["fee_totals"]), 5)
        self.assertGreater(len(bundle["semester_fees"]), 20)
        self.assertIsNotNone(bundle["merit_scholarship"])
        self.assertIn("documents_and_procedure", bundle["global_policies"])

    def test_department_search_abbreviations_and_typos(self) -> None:
        cases = {
            "CS": "Department of Computer Science & Information Technology",
            "AI": "Department of Artificial Intelligence",
            "Artifical Inteligence": "Department of Artificial Intelligence",
            "Compter Scince": "Department of Computer Science & Information Technology",
            "Softwre Enginering": "Department of Software Engineering",
            "DPT": "University Institute of Physical Therapy",
            "LBS": "Lahore Business School",
            "Pharm-D": "Department of Pharmacy",
            "MBBS": "University College of Medicine and Dentistry",
            "Data Science": "Department of Artificial Intelligence",
        }
        for query, expected in cases.items():
            results = self.searcher.search(query, top_k=3)
            self.assertTrue(results, f"No results returned for query: {query}")
            self.assertEqual(
                results[0].department_name,
                expected,
                f"Query '{query}' resolved to '{results[0].department_name}' instead of '{expected}'",
            )

    def test_partial_department_marks_unavailable_honestly(self) -> None:
        ucmd = get_department_bundle("University College of Medicine and Dentistry")
        self.assertIsNotNone(ucmd)
        assert ucmd is not None
        self.assertEqual(ucmd["department"]["has_admission_criteria"], 0)
        self.assertEqual(ucmd["department"]["has_fee_structure"], 0)
        self.assertEqual(len(ucmd["fee_totals"]), 0)
        self.assertIsNone(ucmd["merit_scholarship"])
        self.assertIn("NOT eligible", ucmd["department"]["scholarship_exclusion_note"])
        self.assertTrue(
            any(UNAVAILABLE_MSG in (a.get("minimum_marks_or_percentage") or "") for a in ucmd["admission_criteria"])
        )

        iq = get_department_bundle("Department of International Qualifications")
        self.assertIsNotNone(iq)
        assert iq is not None
        self.assertEqual(iq["department"]["has_admission_criteria"], 0)
        self.assertEqual(iq["department"]["fee_pdf_url"], UNAVAILABLE_MSG)

    def test_rag_retrieval_and_grounded_answer(self) -> None:
        chunks = retrieve_relevant_chunks(
            "What is the total degree cost and eligibility for BS Artificial Intelligence?",
            department_name="Department of Artificial Intelligence",
            top_k=6,
        )
        self.assertGreater(len(chunks), 0)
        self.assertTrue(any(c["chunk_type"] == "fee_structure" for c in chunks))
        self.assertTrue(any(c["chunk_type"] == "admission_criteria" for c in chunks))

        res = answer_question(
            "What is the entry test requirement and total degree cost for BS Artificial Intelligence?",
            department_name="Department of Artificial Intelligence",
        )
        self.assertTrue(res["answer"].strip())
        self.assertGreater(len(res["sources"]), 0)

    def test_streamlit_app_renders_and_searches(self) -> None:
        from streamlit.testing.v1 import AppTest

        app_path = os.path.join(BASE_DIR, "app.py")
        at = AppTest.from_file(app_path, default_timeout=20)
        at.run()
        self.assertFalse(at.exception, f"Initial AppTest raised exception: {at.exception}")

        # Simulate entering a misspelled department name ONLY
        at.text_input(key="dept_query_input").input("Artifical Inteligence").run()
        self.assertFalse(at.exception, f"Search AppTest raised exception: {at.exception}")
        self.assertEqual(
            at.session_state["selected_department"],
            "Department of Artificial Intelligence",
        )

        # Simulate searching for partial department UCMD
        at.text_input(key="dept_query_input").set_value("UCMD").run()
        self.assertFalse(at.exception, f"UCMD AppTest raised exception: {at.exception}")
        self.assertEqual(
            at.session_state["selected_department"],
            "University College of Medicine and Dentistry",
        )


if __name__ == "__main__":
    unittest.main()
