"""Analysis settings shared by Polminer's data transformations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal


ClubField = Literal["historical_club", "historical_subparty"]
EdgeMode = Literal["directed", "mutual"]


@dataclass(frozen=True)
class AnalysisSpec:
    """Filters and edge rules for an interaction network.

    Dates are inclusive. Club labels are applied to both ends of an interaction,
    so a club-scoped graph contains only ties within the selected group(s). By
    default, both endpoints must be present in the account crosswalk; set
    ``registered_accounts_only=False`` to include external accounts as nodes.
    Accounts replying to, retweeting, or quoting themselves (mostly threads) are
    not ties between two accounts and are left out unless
    ``include_self_interactions=True``.
    """

    start_date: date | None = None
    end_date: date | None = None
    interaction_types: tuple[str, ...] = ("retweet", "reply", "quote")
    source_artifacts: tuple[str, ...] = ()
    account_ids: tuple[str, ...] = ()
    registered_accounts_only: bool = True
    include_self_interactions: bool = False
    club_field: ClubField | None = None
    club_labels: tuple[str, ...] = ()
    edge_mode: EdgeMode = "directed"
    min_weight: int = 1

    def __post_init__(self) -> None:
        allowed_types = {"retweet", "reply", "quote"}
        if not self.interaction_types or not set(self.interaction_types) <= allowed_types:
            raise ValueError(f"interaction_types must be a non-empty subset of {sorted(allowed_types)}")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        if self.club_field not in {None, "historical_club", "historical_subparty"}:
            raise ValueError("club_field must be 'historical_club' or 'historical_subparty'")
        if self.club_field is None and self.club_labels:
            raise ValueError("club_labels requires club_field")
        if self.club_field is not None and not self.club_labels:
            raise ValueError("club_field requires at least one club label")
        if self.edge_mode not in {"directed", "mutual"}:
            raise ValueError("edge_mode must be 'directed' or 'mutual'")
        if self.min_weight < 1:
            raise ValueError("min_weight must be at least 1")
