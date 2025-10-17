from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import List, Optional


class Carrier(str, Enum):
    CHRONOPOST = "chronopost"
    BRT = "brt"


@dataclass
class TrackingEvent:
    status_text: str
    location: Optional[str]
    event_time: Optional[datetime]
    raw_payload: Optional[str] = None


@dataclass
class TrackingResult:
    carrier: Carrier
    tracking_number: str
    status_text: Optional[str]
    location: Optional[str]
    event_time: Optional[datetime]
    estimated_delivery: Optional[datetime]
    events: List[TrackingEvent]
    raw_payload: Optional[str] = None


class BaseCarrierClient:
    def fetch(self, tracking_number: str) -> TrackingResult:
        raise NotImplementedError
