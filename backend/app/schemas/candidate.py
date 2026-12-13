from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class CandidateProfileUpdate(BaseModel):
    nom: Optional[str] = Field(None, max_length=100)
    prenom: Optional[str] = Field(None, max_length=100)
    telephone: Optional[str] = None
    CIN: Optional[str] = Field(None, max_length=50)
    passport: Optional[str] = Field(None, max_length=50)
    pays: Optional[str] = Field(None, max_length=100)
    dateNaissance: Optional[date] = None
    sexe: Optional[str] = Field(None, max_length=20)
    adresse: Optional[str] = Field(None, max_length=255)
    universite: Optional[str] = Field(None, description="IIT ou ISB")
    dernierDiplomeObtenu: Optional[str] = Field(None, max_length=50)
    anneeObtention: Optional[str] = Field(None, max_length=20)
    diplomeSouhaite: Optional[str] = Field(None, max_length=100)
    niveau: Optional[int] = Field(None, ge=1, le=3)
    cours: Optional[str] = Field(None, max_length=50)
    sourceConnaissanceUniversite: Optional[str] = Field(None, max_length=50)
    niveau_etudes: Optional[str] = Field(None, description="lycéen, bac, bac+1, bac+2, bac+3, équivalence")
    etablissement_origine: Optional[str] = Field(None, max_length=200)
    specialites: Optional[List[str]] = Field(default=None, max_length=5)
    interets: Optional[List[str]] = Field(default=None, max_length=10)
    matieres_preferees: Optional[List[str]] = Field(default=None, max_length=5)
    objectif_professionnel: Optional[str] = Field(None, max_length=500)
    contraintes: Optional[str] = Field(None, max_length=500)
    etablissement_vise: Optional[str] = Field(None, description="IIT, ISB, indifférent")


class CandidateProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nom: str = ""
    prenom: str = ""
    email: str = ""
    telephone: Optional[str] = None
    CIN: Optional[str] = None
    passport: Optional[str] = None
    pays: Optional[str] = None
    dateNaissance: Optional[date] = None
    sexe: Optional[str] = None
    adresse: Optional[str] = None
    universite: Optional[str] = None
    dernierDiplomeObtenu: Optional[str] = None
    anneeObtention: Optional[str] = None
    diplomeSouhaite: Optional[str] = None
    niveau: Optional[int] = None
    cours: Optional[str] = None
    sourceConnaissanceUniversite: Optional[str] = None
    niveau_etudes: Optional[str] = None
    etablissement_origine: Optional[str] = None
    specialites: List[str] = []
    interets: List[str] = []
    matieres_preferees: List[str] = []
    objectif_professionnel: Optional[str] = None
    contraintes: Optional[str] = None
    etablissement_vise: str = "indifférent"
    statut_dossier: str = "EXPLORATION"
    enseignant_affecte_id: Optional[int] = None
    affectation_statut: Optional[str] = None
    orientationValidee: Optional[str] = None
    orientationStatut: Optional[str] = None
    preregistration_id: Optional[int] = None
    preinscription_statut: Optional[str] = None
    qcm_id: Optional[int] = None
    qcm_score: Optional[float] = None
    qcm_niveau: Optional[str] = None
    qcm_date: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ValidateOrientationRequest(BaseModel):
    filiere: str
    statut: str = "validée"
    motif: Optional[str] = None


class CandidateSummaryResponse(BaseModel):
    candidate_id: int
    nom_complet: str
    parcours_actuel: str
    synthese_conversationnelle: str
    points_a_approfondir: List[str]
    formations_ciblees: List[str]
    qcm_score: Optional[float] = None
    qcm_niveau: Optional[str] = None
    qcm_date: Optional[str] = None


class AutoAssignResponse(BaseModel):
    candidate_id: int
    enseignant_propose_id: int
    enseignant_nom: str
    statut: str = "auto_proposed"
    score_affinite: float
    motif: str


class AssignRequest(BaseModel):
    enseignant_id: int
    motif: Optional[str] = Field(None, description="Motif de validation ou de modification")


class AssignmentDetailResponse(BaseModel):
    candidate_id: int
    enseignant_id: Optional[int]
    enseignant_nom: Optional[str]
    statut: Optional[str]
    date_affectation: Optional[datetime]
    motif: Optional[str]
