"""Use cases run inside an authorized, serialized operator/award session."""

from collections.abc import Collection, Mapping
from typing import Protocol, TypeVar

from .domain import OccupiedSlot, Slot, check_destination

T = TypeVar('T', covariant=True)


class Reservations(Protocol[T]):
    """All operations refer to one award and the requesting operator."""

    def occupied(self, slot: Slot) -> bool: ...
    def replace_current(self, slot: Slot) -> T:
        """Atomically switch slots or keep the current one on failure."""
        ...


def reserve(
    reservations: Reservations[T],
    slot: Slot,
    *,
    operating: bool,
    plan: Mapping[str, Collection[str]],
) -> T:
    check_destination(slot, operating=operating, plan=plan)
    if reservations.occupied(slot):
        raise OccupiedSlot
    return reservations.replace_current(slot)
