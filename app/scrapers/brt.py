from __future__ import annotations

from datetime import datetime
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from .base import BaseCarrierClient, Carrier, TrackingEvent, TrackingResult
from ..config import settings


class BRTClient(BaseCarrierClient):
    BASE_HEADERS = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,it;q=0.6",
        "Referer": "https://www.mybrt.it/",
    }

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
            events.append(TrackingEvent(status_text=text, location=None, event_time=None))

        if events and not status_text:
            status_text = events[0].status_text

        return TrackingResult(
            carrier=Carrier.BRT,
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
        # Try a common track URL used by BRT (best-effort; structure may vary)
        urls = [
            f"https://vas.brt.it/vas/sped_det_show_en.htm?pnr={tracking_number}",
            f"https://www.mybrt.it/it/mybrt/track-shipment?shipmentID={tracking_number}",
        ]
        for url in urls:
            try:
                resp = session.get(url, timeout=settings.request_timeout_seconds, allow_redirects=True)
                if resp.status_code == 200 and resp.text:
                    return self._parse_html(resp.text, tracking_number)
            except Exception:
                continue

        return TrackingResult(
            carrier=Carrier.BRT,
            tracking_number=tracking_number,
            status_text=None,
            location=None,
            event_time=None,
            estimated_delivery=None,
            events=[],
            raw_payload=None,
        )
