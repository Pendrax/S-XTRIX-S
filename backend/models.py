import uuid
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field, ConfigDict

from db import now_iso


def new_id() -> str:
    return str(uuid.uuid4())


# ---------- Sessions ----------
class SessionCreate(BaseModel):
    name: str
    hardware: str = "RTL-SDR (gr-gsm)"
    sample_rate: str = "2.048 MSPS"
    gain: str = "auto"
    bands: List[str] = Field(default_factory=lambda: ["GSM900"])
    notes: str = ""
    mode: str = "hardware"
    measurement_point: Optional[Dict[str, Any]] = None


class Session(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    name: str
    status: str = "idle"  # idle | running | stopped
    mode: str = "hardware"  # hardware (real RTL-SDR); data also via import / S XTRIX S
    hardware: str = "RTL-SDR (gr-gsm)"
    sample_rate: str = "2.048 MSPS"
    gain: str = "auto"
    bands: List[str] = Field(default_factory=list)
    notes: str = ""
    created_at: str = Field(default_factory=now_iso)
    started_at: Optional[str] = None
    stopped_at: Optional[str] = None
    stats: Dict[str, Any] = Field(default_factory=lambda: {
        "observations": 0, "cells": 0, "events": 0, "packets": 0
    })


# ---------- Measurement Points ----------
class MeasurementPointCreate(BaseModel):
    session_id: str
    name: str = "Point de mesure"
    lat: float
    lon: float
    source: str = "manual"  # manual | gps
    accuracy_m: Optional[float] = None
    notes: str = ""


class MeasurementPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    session_id: str
    name: str = "Point de mesure"
    lat: float
    lon: float
    source: str = "manual"
    accuracy_m: Optional[float] = None
    notes: str = ""
    created_at: str = Field(default_factory=now_iso)


# ---------- Observations ----------
class Observation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    session_id: str
    timestamp: str = Field(default_factory=now_iso)
    frequency_mhz: float
    power_dbm: Optional[float] = None
    arfcn: int
    cell_id: int
    lac: int
    mcc: int
    mnc: int
    operator: str = ""
    band: str = ""
    neighbors: List[int] = Field(default_factory=list)
    cell_key: str = ""
    point_id: Optional[str] = None
    raw: str = ""


# ---------- Cells ----------
class Cell(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    cell_key: str
    session_ids: List[str] = Field(default_factory=list)
    mcc: int
    mnc: int
    lac: int
    cell_id: int
    arfcn: int
    frequency_mhz: float
    operator: str = ""
    band: str = ""
    status: str = "active"  # active | lost
    first_seen: str = Field(default_factory=now_iso)
    last_seen: str = Field(default_factory=now_iso)
    observation_count: int = 0
    avg_power: Optional[float] = None
    max_power: Optional[float] = None
    min_power: Optional[float] = None
    power_samples: int = 0
    est_lat: Optional[float] = None
    est_lon: Optional[float] = None
    confidence: float = 0.0
    enrichment: Optional[Dict[str, Any]] = None


# ---------- Events ----------
class Event(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    session_id: str
    type: str  # new_cell | arfcn_change | power_shift | lost | reappear | duplicate_merged
    cell_key: str = ""
    severity: str = "info"  # info | warning | critical
    message: str = ""
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=now_iso)


# ---------- Artifacts ----------
class Artifact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    session_id: str
    type: str  # pcap | log
    filename: str
    size: int = 0
    packets: int = 0
    created_at: str = Field(default_factory=now_iso)
