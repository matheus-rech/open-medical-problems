from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple
from app.config import load_bucket_router_config

class BucketRouter:
    """
    Keyword/MeSH-driven routing into fairness buckets with a simple scoring model.

    Returns:
      {
        "router_version": str,
        "bucket": "F1".."F10",
        "override_applied": bool,
        "override_reason": Optional[str],
        "reason": str,
        "scores": {bucket: score},
        "matched_keywords": [...],
        "matched_mesh_ids": [...]
      }
    """
    def __init__(self):
        cfg = load_bucket_router_config()
        self.router_version: str = str(cfg.get("version", "v1"))
        self.default_bucket: str = str(cfg.get("default_bucket", "F2"))
        self.buckets: Dict[str, Dict[str, Any]] = cfg.get("buckets", {}) or {}
        self.overrides: Dict[str, List[str]] = cfg.get("overrides", {}) or {}

    def route(self, text: str, mesh_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        text_lower = (text or "").lower()
        mesh_set = set(mesh_ids or [])

        # 1) Overrides (hard routing)
        for bucket, kws in self.overrides.items():
            for kw in kws:
                kw_l = kw.lower()
                if kw_l and kw_l in text_lower:
                    return {
                        "router_version": self.router_version,
                        "bucket": bucket,
                        "override_applied": True,
                        "override_reason": kw,
                        "reason": f"override keyword match: {kw}",
                        "scores": {},
                        "matched_keywords": [kw],
                        "matched_mesh_ids": [],
                    }

        # 2) Scoring
        scores: Dict[str, int] = {}
        matched_keywords: List[str] = []
        matched_mesh: List[str] = []

        for bucket, rules in self.buckets.items():
            score = 0

            # keyword matches (+1 each)
            for k in rules.get("keywords", []) or []:
                k_l = str(k).lower()
                if k_l and k_l in text_lower:
                    score += 1
                    matched_keywords.append(k)

            # mesh matches (+2 each)
            for m in rules.get("mesh_ids", []) or []:
                if m in mesh_set:
                    score += 2
                    matched_mesh.append(m)

            scores[bucket] = score

        # 3) Winner
        if not scores:
            return {
                "router_version": self.router_version,
                "bucket": self.default_bucket,
                "override_applied": False,
                "override_reason": None,
                "reason": "no rules configured",
                "scores": {},
                "matched_keywords": [],
                "matched_mesh_ids": [],
            }

        best_bucket = max(scores, key=scores.get)
        best_score = scores.get(best_bucket, 0)

        if best_score <= 0:
            best_bucket = self.default_bucket

        return {
            "router_version": self.router_version,
            "bucket": best_bucket,
            "override_applied": False,
            "override_reason": None,
            "reason": "scored routing",
            "scores": scores,
            "matched_keywords": sorted(set(matched_keywords)),
            "matched_mesh_ids": sorted(set(matched_mesh)),
        }
