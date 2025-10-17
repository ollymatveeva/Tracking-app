from __future__ import annotations

import json
from datetime import datetime
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from .base import BaseCarrierClient, Carrier, TrackingEvent, TrackingResult
from ..config import settings


class ChronopostClient(BaseCarrierClient):
    BASE_HEADERS = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def _attempt_json(self, session: requests.Session, tracking_number: str) -> Optional[TrackingResult]:
        candidates = [
            # Known public-like endpoints sometimes available
            f"https://www.chronopost.fr/tracking-no-auth-ws/shipment-tracking?language=en&shipmentNumber={tracking_number}",
            f"https://www.chronopost.fr/tracking-no-auth-ws/parcel-tracking?language=en&parcelNumber={tracking_number}",
        ]
        for url in candidates:
            try:
                resp = session.get(url, timeout=settings.request_timeout_seconds)
                if resp.status_code == 200 and resp.headers.get("Content-Type", "").startswith("application/json"):
                    data = resp.json()
                    return self._parse_json(data, tracking_number)
            except Exception:
                continue
        return None

    def _parse_json(self, data: dict, tracking_number: str) -> TrackingResult:
        # This parsing is best-effort; structure may differ. We attempt to find common keys.
        def parse_dt(val: Optional[str]) -> Optional[datetime]:
            if not val:
                return None
            for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M"):
                try:
                    return datetime.strptime(val, fmt)
                except Exception:
                    continue
            return None

        status_text = None
        location = None
        event_time = None
        estimated_delivery = None
        events: List[TrackingEvent] = []

        # Try common structures
        timeline = None
        if isinstance(data, dict):
            timeline = data.get("timeline") or data.get("events") or data.get("shipmentEvents")
            status_text = data.get("status") or data.get("currentStatus") or data.get("lastStatus")
            location = data.get("location") or data.get("lastLocation")
            event_time = parse_dt(data.get("date") or data.get("eventDate"))
            estimated_delivery = parse_dt(data.get("estimatedDelivery"))
        if isinstance(timeline, list):
            for ev in timeline:
                if not isinstance(ev, dict):
                    continue
                events.append(
                    TrackingEvent(
                        status_text=str(ev.get("label") or ev.get("status") or ev.get("description") or "").strip(),
                        location=(ev.get("site") or ev.get("location") or None),
                        event_time=parse_dt(ev.get("date") or ev.get("eventDate")),
                        raw_payload=json.dumps(ev, ensure_ascii=False),
                    )
                )
            # Use first (latest) event as current if missing
            if events and (not status_text or not event_time):
                status_text = status_text or events[0].status_text
                event_time = event_time or events[0].event_time
                location = location or events[0].location

        return TrackingResult(
            carrier=Carrier.CHRONOPOST,
            tracking_number=tracking_number,
            status_text=status_text,
            location=location,
            event_time=event_time,
            estimated_delivery=estimated_delivery,
            events=events,
            raw_payload=json.dumps(data, ensure_ascii=False),
        )

    def _parse_html(self, html: str, tracking_number: str) -> TrackingResult:
        soup = BeautifulSoup(html, "html.parser")
        status_text: Optional[str] = None
        location: Optional[str] = None
        event_time: Optional[datetime] = None
        estimated_delivery: Optional[datetime] = None
        events: List[TrackingEvent] = []

        # Try to find a status headline
        headline = soup.select_one(".tracking-summary, .parcel-status, .shipment-status, h1, h2")
        if headline:
            status_text = headline.get_text(strip=True)

        # Attempt to parse event rows
        for row in soup.select("table tr, .timeline .event, .tracking-event"):
            cols = [c.get_text(strip=True) for c in row.select("td, .col")]
            text = " ".join(cols).strip()
            if not text:
                text = row.get_text(strip=True)
            if not text:
                continue
            # Heuristic split
            evt_status = text
            evt_location = None
            evt_time = None
            # Try find date-like substring
            # (This is best-effort; improves over time)
            events.append(TrackingEvent(status_text=evt_status, location=evt_location, event_time=evt_time))

        # Use first event as current if none found
        if events and not status_text:
            status_text = events[0].status_text

        return TrackingResult(
            carrier=Carrier.CHRONOPOST,
            tracking_number=tracking_number,
            status_text=status_text,
            location=location,
            event_time=event_time,
            estimated_delivery=estimated_delivery,
            events=events,
            raw_payload=None,
        )

    def fetch(self, tracking_number: str) -> TrackingResult:
        session = requests.Session()
        session.headers.update(self.BASE_HEADERS)

        # Try JSON endpoint(s) first
        json_res = self._attempt_json(session, tracking_number)
        if json_res:
            return json_res

        # Fallback to HTML form GET
        urls = [
            f"https://www.chronopost.fr/en/track-your-parcel?listeNumerosLT={tracking_number}",
            f"https://www.chronopost.fr/fr/expedier/recapitulatif-suivi?listeNumerosLT={tracking_number}",
        ]
        for url in urls:
            try:
                resp = session.get(url, timeout=settings.request_timeout_seconds)
                if resp.status_code == 200 and resp.text:
                    return self._parse_html(resp.text, tracking_number)
            except Exception:
                continue

        return TrackingResult(
            carrier=Carrier.CHRONOPOST,
            tracking_number=tracking_number,
            status_text=None,
            location=None,
            event_time=None,
            estimated_delivery=None,
            events=[],
            raw_payload=None,
        )
