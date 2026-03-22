from __future__ import annotations
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

class CarePhase(str, Enum):
    A1="A1"; A2="A2"; A3="A3"; A4="A4"; A5="A5"; A6="A6"; A7="A7"

class Category(str, Enum):
    B1="B1"; B2="B2"; B3="B3"; B4="B4"; B5="B5"; B6="B6"; B7="B7"; B8="B8"; B9="B9"

class FairnessBucket(str, Enum):
    F1="F1"; F2="F2"; F3="F3"; F4="F4"; F5="F5"; F6="F6"; F7="F7"; F8="F8"; F9="F9"; F10="F10"

class WhyOpenTag(str, Enum):
    C1="C1"; C2="C2"; C3="C3"; C4="C4"; C5="C5"; C6="C6"; C7="C7"; C8="C8"; C9="C9"; C10="C10"

class QuoteSpan(BaseModel):
    text: str
    section_id: str
    start_offset: int
    end_offset: int

class GoldTrueProblem(BaseModel):
    work_id: str
    canonical_statement: str
    quote_spans: List[QuoteSpan]
    care_phase: CarePhase
    category: Category
    fairness_bucket: FairnessBucket
    why_open_tags: List[WhyOpenTag] = Field(default_factory=list)
    reviewer_1: str
    sampling_reason: Optional[str] = None

class DuplicateGroupMember(BaseModel):
    instance_id: str

class GoldDuplicateGroup(BaseModel):
    canonical_uncertainty: str
    member_instances: List[DuplicateGroupMember]
