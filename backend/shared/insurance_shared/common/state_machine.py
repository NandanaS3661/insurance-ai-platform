"""Generic transition-table state machine (SDD §10).

Each owning service declares its lifecycle once; endpoints call ``check`` and never set status directly.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from insurance_shared.common.errors import ApiError, field_error


@dataclass(frozen=True)
class Transition:
    name: str
    sources: frozenset[str]
    target: str
    actors: frozenset[str]

    @classmethod
    def of(cls, name: str, sources: Iterable[str], target: str, actors: Iterable[str]) -> Transition:
        return cls(name, frozenset(sources), target, frozenset(actors))


@dataclass
class StateMachine:
    entity: str
    transitions: list[Transition] = field(default_factory=list)

    def find(self, name: str) -> Transition:
        for t in self.transitions:
            if t.name == name:
                return t
        raise KeyError(name)

    def check(self, name: str, current: str, actor_role: str) -> Transition:
        """Validate that ``actor_role`` may perform transition ``name`` from ``current``.

        Raises 409 INVALID_STATUS_TRANSITION when the current state does not allow it, and
        403 FORBIDDEN when the state allows it but not for this actor.
        """
        t = self.find(name)
        if current not in t.sources:
            raise ApiError(
                409,
                "INVALID_STATUS_TRANSITION",
                f"{self.entity} cannot go from {current} to {t.target}.",
                [field_error("status", f"cannot go from {current} to {t.target}")],
            )
        if actor_role not in t.actors:
            raise ApiError(403, "FORBIDDEN", f"Your role cannot perform '{name}' on this {self.entity.lower()}.")
        return t

    def allowed(self, current: str, actor_role: str) -> list[str]:
        """Names of transitions available to ``actor_role`` in state ``current``."""
        return [t.name for t in self.transitions if current in t.sources and actor_role in t.actors]
