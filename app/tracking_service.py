from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from .repo import Repository
from .scrapers import Carrier, ChronopostClient, BRTClient
from .models import Parcel


def get_client(carrier: Carrier):
    if carrier == Carrier.CHRONOPOST:
        return ChronopostClient()
    if carrier == Carrier.BRT:
        return BRTClient()
    raise ValueError(f"Unsupported carrier: {carrier}")


def check_and_update_parcel(session: Session, parcel_id: int, *, only_on_change: bool = False) -> Optional[str]:
    repo = Repository(session)
    parcel = repo.session.get(Parcel, parcel_id)
    if parcel is None:
        return None

    try:
        client = get_client(Carrier(parcel.carrier))
    except Exception:
        return None

    # Capture previous snapshot for change detection
    prev_status = parcel.last_status
    prev_location = parcel.last_location
    prev_event_time = parcel.last_event_time

    result = client.fetch(parcel.tracking_number)

    events = [
        {
            "status_text": e.status_text,
            "location": e.location,
            "event_time": e.event_time,
            "raw_payload": e.raw_payload,
        }
        for e in result.events
    ]

    repo.save_tracking_update(
        parcel,
        status_text=result.status_text,
        location=result.location,
        event_time=result.event_time,
        estimated_delivery=result.estimated_delivery,
        events=events,
        raw_payload=result.raw_payload,
    )

    # If only notifying on change, bail if nothing notable changed
    if only_on_change:
        if (
            result.status_text == prev_status
            and result.location == prev_location
            and result.event_time == prev_event_time
        ):
            return None

    # Build human summary
    lines = []
    title = parcel.alias or f"{parcel.carrier.upper()} {parcel.tracking_number}"
    if result.status_text:
        lines.append(f"Status: {result.status_text}")
    if result.location:
        lines.append(f"Location: {result.location}")
    if result.event_time:
        try:
            time_str = result.event_time.strftime("%Y-%m-%d %H:%M")
        except Exception:
            time_str = str(result.event_time)
        lines.append(f"Time: {time_str}")
    if result.estimated_delivery:
        try:
            eta_str = result.estimated_delivery.strftime("%Y-%m-%d %H:%M")
        except Exception:
            eta_str = str(result.estimated_delivery)
        lines.append(f"ETA: {eta_str}")

    # Heuristic: flag when ready for pickup
    ready_keywords = [
        "ready for pickup",
        "ready for pick-up",
        "available for pickup",
        "available for collection",
        "awaiting pickup",
        "pick up at",
        "pick-up at",
        "relay point",
        "parcelshop",
        "locker",
        "pick-up point",
    ]
    status_lower = (result.status_text or "").lower()
    if any(k in status_lower for k in ready_keywords):
        lines.append("READY FOR PICKUP ✅")
    if not lines:
        lines.append("No details available yet.")
    return f"{title}\n" + "\n".join(lines)
