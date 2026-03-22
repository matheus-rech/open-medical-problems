import os
from pathlib import Path
from functools import lru_cache
import yaml

BASE_DIR = Path(__file__).resolve().parent.parent

@lru_cache()
def load_scheduler_config() -> dict:
    path = BASE_DIR / "configs" / "scheduler.yaml"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data

@lru_cache()
def load_bucket_router_config() -> dict:
    path = BASE_DIR / "configs" / "bucket_router.yaml"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data


@lru_cache()
def load_scoring_config() -> dict:
    path = BASE_DIR / "configs" / "scoring.yaml"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data
