import shutil
import unittest

from benchmarks.evaluate import evaluate
from benchmarks.tasks import TASKS


REFERENCES = {
    "normalize_records": """def normalize_records(records):
    return [{'name': (r.get('name') or '').strip(), 'email': (r.get('email') or '').strip().lower(),
             'active': r.get('active') is True} for r in records if isinstance(r, dict)]
""",
    "merge_intervals": """def merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged
""",
    "group_anagrams": """def group_anagrams(words):
    groups = {}
    for word in words:
        groups.setdefault(tuple(sorted(word.lower())), []).append(word)
    return list(groups.values())
""",
    "running_total": """from itertools import accumulate
def running_total(values):
    return list(accumulate(values))
""",
    "slugify": """import re
def slugify(text):
    return re.sub(r'[^a-zA-Z0-9]+', '-', text).strip('-').lower()
""",
}


@unittest.skipUnless(shutil.which("bwrap"), "Bubblewrap required for the local benchmark")
class BenchmarkTests(unittest.TestCase):
    def test_reference_solutions_pass(self):
        for task in TASKS:
            with self.subTest(task=task["id"]):
                result = evaluate(task, REFERENCES[task["id"]])
                self.assertEqual(result["status"], "passed", result)
                self.assertEqual(result["passed"], len(task["cases"]))

    def test_wrong_answer_gets_partial_credit(self):
        task = next(item for item in TASKS if item["id"] == "running_total")
        result = evaluate(task, "def running_total(values): return []")
        self.assertEqual(result, {"status": "failed", "passed": 1, "total": len(task["cases"])})
