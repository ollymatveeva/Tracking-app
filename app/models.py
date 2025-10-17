from __future__ import annotations

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    Text,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    chat_id = Column(Integer, unique=True, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    parcels = relationship("Parcel", back_populates="user", cascade="all, delete-orphan")


class Parcel(Base):
    __tablename__ = "parcels"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    carrier = Column(String(50), nullable=False, index=True)
    tracking_number = Column(String(100), nullable=False)
    alias = Column(String(200), nullable=True)

    last_status = Column(String(500), nullable=True)
    last_location = Column(String(200), nullable=True)
    last_event_time = Column(DateTime, nullable=True)
    estimated_delivery = Column(DateTime, nullable=True)

    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="parcels")
    events = relationship("ParcelEvent", back_populates="parcel", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("user_id", "carrier", "tracking_number", name="uq_user_carrier_tracking"),
    )


class ParcelEvent(Base):
    __tablename__ = "parcel_events"

    id = Column(Integer, primary_key=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id"), nullable=False, index=True)
    status_text = Column(String(500), nullable=False)
    location = Column(String(200), nullable=True)
    event_time = Column(DateTime, nullable=True)
    raw_payload = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    parcel = relationship("Parcel", back_populates="events")
