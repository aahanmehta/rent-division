"""ORM models: House, Room, Participant, Bid, Result."""

import json
import secrets
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from rent_division import FACTOR, bid_floor

RULES = ("lexislack", "maximin")
DEFAULT_RULE = "lexislack"
STATUS_OPEN = "open"
STATUS_SOLVED = "solved"


def utcnow() -> datetime:
    # Stored naive in SQLite; always UTC.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_token() -> str:
    return secrets.token_urlsafe(32)


class House(Base):
    __tablename__ = "houses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    total_rent: Mapped[float] = mapped_column(Float)
    # Unused: kept so existing databases need no migration. Every house uses
    # the current FACTOR (see floor below).
    factor: Mapped[float] = mapped_column(Float, default=FACTOR)
    rule: Mapped[str] = mapped_column(String(20), default=DEFAULT_RULE)
    admin_token: Mapped[str] = mapped_column(String(64), unique=True, default=new_token)
    status: Mapped[str] = mapped_column(String(20), default=STATUS_OPEN)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    rooms: Mapped[list["Room"]] = relationship(
        back_populates="house", cascade="all, delete-orphan", order_by="Room.position"
    )
    participants: Mapped[list["Participant"]] = relationship(
        back_populates="house", cascade="all, delete-orphan", order_by="Participant.position"
    )
    results: Mapped[list["Result"]] = relationship(
        back_populates="house", cascade="all, delete-orphan"
    )

    # -- derived helpers used by routes and templates ---------------------
    @property
    def m(self) -> int:
        return len(self.participants)

    @property
    def n(self) -> int:
        return len(self.rooms)

    @property
    def floor(self) -> float:
        return bid_floor(self.total_rent, self.m, self.n)

    @property
    def average_room_rent(self) -> float:
        return self.total_rent / self.m if self.m else 0.0

    @property
    def all_submitted(self) -> bool:
        return bool(self.participants) and all(
            p.submitted_at is not None for p in self.participants
        )

    @property
    def is_solved(self) -> bool:
        return self.status == STATUS_SOLVED

    @property
    def other_rule(self) -> str:
        return "lexislack" if self.rule == "maximin" else "maximin"

    def result_for(self, rule: str) -> "Result | None":
        return next((r for r in self.results if r.rule == rule), None)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    house_id: Mapped[int] = mapped_column(ForeignKey("houses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer)

    house: Mapped[House] = relationship(back_populates="rooms")


class Participant(Base):
    __tablename__ = "participants"

    id: Mapped[int] = mapped_column(primary_key=True)
    house_id: Mapped[int] = mapped_column(ForeignKey("houses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer)
    token: Mapped[str] = mapped_column(String(64), unique=True, default=new_token)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    house: Mapped[House] = relationship(back_populates="participants")
    bids: Mapped[list["Bid"]] = relationship(
        back_populates="participant", cascade="all, delete-orphan"
    )

    def bid_by_room(self) -> dict[int, float]:
        return {b.room_id: b.value for b in self.bids}


class Bid(Base):
    __tablename__ = "bids"
    __table_args__ = (UniqueConstraint("participant_id", "room_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    participant_id: Mapped[int] = mapped_column(
        ForeignKey("participants.id", ondelete="CASCADE")
    )
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    value: Mapped[float] = mapped_column(Float)

    participant: Mapped[Participant] = relationship(back_populates="bids")
    room: Mapped[Room] = relationship()


class Result(Base):
    __tablename__ = "results"
    __table_args__ = (UniqueConstraint("house_id", "rule"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    house_id: Mapped[int] = mapped_column(ForeignKey("houses.id", ondelete="CASCADE"))
    rule: Mapped[str] = mapped_column(String(20))
    payload_json: Mapped[str] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    house: Mapped[House] = relationship(back_populates="results")

    @property
    def payload(self) -> dict:
        return json.loads(self.payload_json)
