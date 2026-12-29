"""Reservation policy, independent of persistence and delivery channels."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Slot:
    band: str
    mode: str


class InactiveAward(Exception):
    pass


class DisabledSlot(Exception):
    pass


class OccupiedSlot(Exception):
    pass


def check_destination(slot: Slot, *, operating: bool, plan: Mapping[str, Collection[str]]) -> None:
    if not operating:
        raise InactiveAward
    if slot.mode not in plan.get(slot.band, ()):
        raise DisabledSlot


def may_release(*, active: bool, owner: bool, administrator: bool) -> bool:
    return active and (owner or administrator)
