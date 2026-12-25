from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

ReportType = Literal["arrived", "stopped", "low_pressure", "no_water"]


class ReportIn(BaseModel):
    ward_no: int = Field(ge=1, le=200)
    report_type: ReportType
    # A random id the app generates once and keeps on the phone. It is hashed before storage.
    device_id: str = Field(min_length=8, max_length=64)
    note: Optional[str] = Field(default=None, max_length=280)


class ReportOut(BaseModel):
    report_id: int
    ward_no: int
    report_type: ReportType
    reported_at: datetime
