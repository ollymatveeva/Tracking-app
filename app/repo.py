from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from .models import Base, User, Parcel, ParcelEvent


class Repository:
    def __init__(self, session: Session):
        self.session = session

    def create_schema(self) -> None:
        Base.metadata.create_all(self.session.get_bind())

    # Users
    def get_or_create_user(self, chat_id: int) -> User:
        user = self.session.execute(select(User).where(User.chat_id == chat_id)).scalar_one_or_none()
        if user:
            return user
        user = User(chat_id=chat_id)
        self.session.add(user)
        self.session.commit()
        self.session.refresh(user)
        return user

    # Parcels
    def list_parcels(self, user: User) -> list[Parcel]:
        return (
            self.session.execute(select(Parcel).where(Parcel.user_id == user.id).order_by(Parcel.created_at.desc()))
            .scalars()
            .all()
        )

    def get_parcel(self, parcel_id: int, user: User) -> Optional[Parcel]:
        return (
            self.session.execute(select(Parcel).where(Parcel.id == parcel_id, Parcel.user_id == user.id))
            .scalar_one_or_none()
        )

    def add_parcel(
        self,
        user: User,
        carrier: str,
        tracking_number: str,
        alias: Optional[str] = None,
    ) -> Parcel:
        parcel = Parcel(
            user_id=user.id,
            carrier=carrier,
            tracking_number=tracking_number.strip(),
            alias=alias.strip() if alias else None,
        )
        self.session.add(parcel)
        self.session.commit()
        self.session.refresh(parcel)
        return parcel

    def update_parcel_alias(self, parcel: Parcel, alias: Optional[str]) -> Parcel:
        parcel.alias = alias.strip() if alias else None
        self.session.commit()
        self.session.refresh(parcel)
        return parcel

    def update_parcel_tracking(self, parcel: Parcel, tracking_number: str) -> Parcel:
        parcel.tracking_number = tracking_number.strip()
        self.session.commit()
        self.session.refresh(parcel)
        return parcel

    def delete_parcel(self, parcel: Parcel) -> None:
        self.session.delete(parcel)
        self.session.commit()

    # Events & status
    def save_tracking_update(
        self,
        parcel: Parcel,
        status_text: Optional[str],
        location: Optional[str],
        event_time: Optional[datetime],
        estimated_delivery: Optional[datetime],
        events: Iterable[dict],
        raw_payload: Optional[str] = None,
    ) -> Parcel:
        # Insert new events if not already present (by tuple key)
        existing = {(e.status_text, e.location, e.event_time) for e in parcel.events}
        for ev in events:
            key = (ev.get("status_text"), ev.get("location"), ev.get("event_time"))
            if key not in existing:
                self.session.add(
                    ParcelEvent(
                        parcel_id=parcel.id,
                        status_text=ev.get("status_text") or "",
                        location=ev.get("location"),
                        event_time=ev.get("event_time"),
                        raw_payload=ev.get("raw_payload"),
                    )
                )
        parcel.last_status = status_text
        parcel.last_location = location
        parcel.last_event_time = event_time
        parcel.estimated_delivery = estimated_delivery
        self.session.commit()
        self.session.refresh(parcel)
        return parcel
