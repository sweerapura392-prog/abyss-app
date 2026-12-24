from dataclasses import dataclass
from typing import Optional

KINDS = ("fact", "preference", "event", "milestone", "note", "notification")


@dataclass
class Memory:
    id: int
    kind: str
    content: str
    importance: float
    created_at: float
    updated_at: float
    expires_at: Optional[float]
    source: str
    sensitive: bool

    @classmethod
    def from_row(cls, r):
        return cls(r["id"], r["kind"], r["content"], r["importance"], r["created_at"],
                   r["updated_at"], r["expires_at"], r["source"], bool(r["sensitive"]))
