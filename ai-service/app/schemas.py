"""Request/response models. Field names are camelCase to match the Spring Boot backend."""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


class Telemetry(BaseModel):
    vehicleId: Optional[str] = None
    timestamp: Optional[datetime] = None
    rpm: float = 0
    speedKph: float = 0
    coolantTempC: float = 0
    engineLoadPct: float = 0
    throttlePositionPct: float = 0
    fuelLevelPct: float = 0
    dtcs: list[str] = Field(default_factory=list)


class Alert(BaseModel):
    code: str
    severity: str = "WARNING"
    metric: Optional[str] = None
    message: Optional[str] = None
    value: Optional[float] = None


class DailySummary(BaseModel):
    """One day of telemetry, aggregated by the backend (see app/ml/features.py for definitions)."""
    day: date
    samples: int = 0
    rpmAvg: Optional[float] = None
    speedAvg: Optional[float] = None
    coolantAvg: Optional[float] = None
    coolantMax: Optional[float] = None
    coolantSqAvg: Optional[float] = None
    loadAvg: Optional[float] = None
    throttleAvg: Optional[float] = None
    idleSamples: int = 0
    idleRpmAvg: Optional[float] = None
    idleRpmSqAvg: Optional[float] = None
    idleCoolantAvg: Optional[float] = None
    idleLoadAvg: Optional[float] = None
    lowIdleSamples: int = 0
    cruiseSamples: int = 0
    cruiseCoolantAvg: Optional[float] = None
    cruiseRpmPerKph: Optional[float] = None
    cruiseLoadAvg: Optional[float] = None
    movingStallSamples: int = 0
    implausibleCoolantSamples: int = 0
    speedDropoutSamples: int = 0
    dtcCounts: dict[str, int] = Field(default_factory=dict)


class DiagnoseRequest(BaseModel):
    vehicleId: str
    vehicleDescription: Optional[str] = None
    vehicleYear: Optional[int] = None
    telemetry: Optional[Telemetry] = None
    dtcs: list[str] = Field(default_factory=list)
    alerts: list[Alert] = Field(default_factory=list)
    question: Optional[str] = Field(default=None, max_length=500)
    # history for the trained model: latest raw readings (oldest first) and per-day summaries
    recent: list[Telemetry] = Field(default_factory=list)
    dailyHistory: list[DailySummary] = Field(default_factory=list)


class Reference(BaseModel):
    code: str
    title: str
    score: float


class CauseScore(BaseModel):
    id: str
    title: str
    system: str
    confidence: float


class RootCauseResult(CauseScore):
    mechanism: str               # how it happened
    contributing: list[str]      # what usually leads to it
    evidence: list[str]          # what in this car's data points to it


class Onset(BaseModel):
    estimatedDate: Optional[date] = None
    daysAgo: Optional[float] = None
    beforeHistory: bool = False
    firstCode: Optional[str] = None
    firstCodeDate: Optional[date] = None
    description: str


class RiskItem(BaseModel):
    system: str
    title: str
    probability: float
    horizonDays: int = 30


class Prognosis(BaseModel):
    outlook: str
    daysToCritical: Optional[float] = None
    criticalMeaning: Optional[str] = None
    risks: list[RiskItem]
    trends: list[str]


class ModelAnalysis(BaseModel):
    modelVersion: str
    rootCause: RootCauseResult
    alternatives: list[CauseScore]
    severity: str
    faultProgress: float         # 0 = just started, 1 = fully developed
    lowConfidence: bool
    onset: Onset
    actions: list[str]           # how to proceed, most urgent first
    prognosis: Prognosis
    historyDays: int
    disclaimer: str


class PartFinding(BaseModel):
    id: str
    name: str
    status: str                  # likely_damaged, pre_existing (problem was there before), no_sign, inspect (OBD can't see it)
    why: str                     # why the incident puts it at risk
    evidence: list[str]          # what in the data points to damage
    inspect: str                 # what to look at by hand
    critical: bool = False
    relatedCauses: list[str] = Field(default_factory=list)


class IncidentAnalysis(BaseModel):
    """Something the driver says happened (crash, flood, bad fuel...) checked against the data."""
    type: str
    title: str
    confidence: float
    zone: Optional[str] = None           # front, rear, left, right, side, rollover
    zoneAssumed: bool = False
    impactSeverity: Optional[str] = None  # minor / severe, from the description
    airbagsDeployed: bool = False
    occurredOn: Optional[date] = None
    daysAgo: Optional[int] = None
    severity: str                         # how urgent the situation is now
    summary: str
    parts: list[PartFinding]
    safety: list[str]
    followUps: list[str]                  # questions that would sharpen the diagnosis


class DiagnoseResponse(BaseModel):
    vehicleId: str
    severity: str  # OK, LOW, MEDIUM, HIGH, CRITICAL
    summary: str
    likelyCauses: list[str]
    recommendedActions: list[str]
    references: list[Reference]
    source: str  # which parts answered, e.g. "incident+model+knowledge-base"
    generatedAt: datetime
    analysis: Optional[ModelAnalysis] = None  # trained-model diagnosis and prognosis
    incident: Optional[IncidentAnalysis] = None  # what the driver described, checked against the data
    writeupId: Optional[str] = None  # fine-tuned writer's version of the summary: GET /writeup/{id}
    passages: list[Reference] = Field(default_factory=list)  # what the RAG retriever found


class KnowledgeEntry(BaseModel):
    code: str
    type: str
    title: str
    system: str
    severity: str
    description: str
    symptoms: list[str]
    causes: list[str]
    actions: list[str]
    metrics: list[str] = Field(default_factory=list)

    def as_text(self) -> str:
        """Text that gets embedded for semantic search."""
        return " ".join([
            self.code, self.title, self.system, self.description,
            "Symptoms: " + "; ".join(self.symptoms),
            "Causes: " + "; ".join(self.causes),
            "Metrics: " + " ".join(self.metrics),
        ])
