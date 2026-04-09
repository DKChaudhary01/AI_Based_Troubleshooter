import json
from difflib import SequenceMatcher
from pathlib import Path


class IssueClassifier:
    def __init__(self, dataset_path: str = "dataset.json"):
        self.dataset_path = Path(__file__).resolve().parent / dataset_path
        self.issues = self._load()

    def _load(self):
        if not self.dataset_path.exists():
            return []
        with self.dataset_path.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data.get("issues", [])

    @staticmethod
    def _score(a: str, b: str) -> float:
        return SequenceMatcher(None, a.lower(), b.lower()).ratio()

    def _issue_score(self, query: str, issue: dict) -> float:
        query_lower = query.lower()
        candidates = [issue.get("issue", "")]
        candidates.extend(issue.get("examples", []))
        best_text_score = max((self._score(query, candidate) for candidate in candidates if candidate), default=0.0)

        keywords = issue.get("keywords", [])
        keyword_hits = sum(1 for keyword in keywords if keyword.lower() in query_lower)
        keyword_bonus = min(0.45, keyword_hits * 0.12)
        return min(1.0, best_text_score + keyword_bonus)

    def classify(self, query: str):
        best = None
        best_score = 0.0
        for issue in self.issues:
            score = self._issue_score(query, issue)
            if score > best_score:
                best = issue
                best_score = score

        if not best:
            return {
                "signature": "general_unknown",
                "category": "general",
                "issue": "Unknown issue",
                "baseline_solution": "Please provide the exact error text and when it appears.",
                "confidence": 0.0,
            }

        return {
            "signature": best.get("signature", "general_unknown"),
            "category": best.get("category", "general"),
            "issue": best.get("issue", "Unknown issue"),
            "baseline_solution": best.get("solution", "No baseline solution."),
            "confidence": round(best_score, 2),
        }
