"""The Deal Ledger: every fact about a deal, each with where it came from.

Agents never pass raw documents to each other. They pass facts. A fact without a
citation cannot be created, so a number in the deck can always be traced back.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SourceKind = Literal["xlsx", "pdf", "email", "public_record", "computed"]


class Citation(BaseModel):
    kind: SourceKind
    file: str
    sheet: str | None = None
    cell: str | None = None
    page: int | None = Field(default=None, ge=1)
    quote: str | None = Field(default=None, max_length=300)
    formula: str | None = None
    inputs: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _points_somewhere(self) -> Citation:
        if self.kind == "xlsx" and not (self.sheet and self.cell):
            raise ValueError("an xlsx citation needs a sheet and a cell")
        if self.kind == "pdf" and self.page is None:
            raise ValueError("a pdf citation needs a page")
        if self.kind == "computed" and not (self.formula and self.inputs):
            raise ValueError("a computed fact needs its formula and the fact keys it used")
        return self


class Fact(BaseModel):
    """One named value about a deal, e.g. key='noi_t12', value=Decimal('651888')."""

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    value: Decimal | int | str
    unit: Literal["usd", "usd_per_year", "ratio", "count", "sqft", "text", "date"]
    citation: Citation
    extracted_by: str
    confidence: float = Field(ge=0.0, le=1.0)
