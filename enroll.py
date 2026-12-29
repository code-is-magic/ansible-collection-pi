"""Validate an operator-provided, single-use network enrollment key."""
from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class JoinKey:
    value: str

    def __post_init__(self):
        if (not isinstance(self.value, str) or not 16 <= len(self.value) <= 512
                or not self.value.isascii() or not self.value.isprintable() or " " in self.value):
            raise SystemExit("Invalid enrollment key")
