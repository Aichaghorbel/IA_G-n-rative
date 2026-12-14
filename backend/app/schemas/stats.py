from typing import Dict, List, Optional
from pydantic import BaseModel


class OverviewStatsResponse(BaseModel):
    conversations: int
    orientations: int
    preinscriptions: int
    entretiens: int
    inscriptions: int


class ProgramDemandItem(BaseModel):
    formation_nom: str
    etablissement: str
    candidatures_count: int
    score_moyen: float


class ProgramsStatsResponse(BaseModel):
    total_iit: int
    total_isb: int
    top_formations: List[ProgramDemandItem]


class FunnelStep(BaseModel):
    step: str
    count: int
    conversion_rate: float


class FunnelStatsResponse(BaseModel):
    steps: List[FunnelStep]
    taux_global_conversion: float


class QCMStatItem(BaseModel):
    formation_nom: str
    moyenne_score: float
    nb_evaluations: int


class QCMStatsResponse(BaseModel):
    statistiques: List[QCMStatItem]


class TeacherStatsResponse(BaseModel):
    enseignant_id: Optional[int] = None
    candidats_affectes: int
    entretiens_total: int
    entretiens_termines: int
    orientations_finales_count: int
    orientations_validees: int


class PublicCampusContact(BaseModel):
    campus_label: str
    adresse: str
    telephone: str
    email: str


class PublicCampusHighlight(BaseModel):
    id: str
    icon: str
    title: str
    summary: str
    image: str
    image_alt: str


class PublicCampusStatsResponse(BaseModel):
    schools_count: int
    total_formations: int
    iit_count: int
    isb_count: int
    rag_documents_count: int
    rag_chunks_count: int
    highlights: List[PublicCampusHighlight]
    contact: PublicCampusContact
