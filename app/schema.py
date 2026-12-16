from typing import Annotated, Literal

from pydantic import BaseModel, Field

Unit = Annotated[float, Field(ge=0, le=1)]


class FieldValue(BaseModel):
    raw: str = ""
    second_read: str | None = None
    value: str | int | None = None
    method: Literal["text", "ocr", "manual", "simulation"]
    page: int = Field(ge=1, le=6)
    box: tuple[Unit, Unit, Unit, Unit] | None = Field(
        default=None, description="Upright normalized x0,y0,x1,y1. Origin at top left."
    )
    state: Literal["ok", "missing", "unreadable", "unparsed"] = "ok"
    review: bool = False


class Page(BaseModel):
    width: int
    height: int
    rotation: int = Field(ge=0, le=270, multiple_of=90)
    engine: str


class Line(BaseModel):
    code: FieldValue
    name: FieldValue
    qty: FieldValue
    price: FieldValue
    amount: FieldValue


class Invoice(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    pages: list[Page]
    vendor: FieldValue
    number: FieldValue
    date: FieldValue
    currency: FieldValue
    total: FieldValue
    lines: list[Line]
    warnings: list[str] = Field(default_factory=list)
