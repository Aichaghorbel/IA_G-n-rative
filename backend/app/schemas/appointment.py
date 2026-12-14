"""
Schémas Pydantic pour les RendezVous et Entretiens.
Strictement conformes au diagramme de classes UML.
"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class AppointmentSlotResponse(BaseModel):
    """Créneau disponible exposé par l'API."""
    id: str
    enseignant_id: int
    enseignant_nom: str
    date_creneau: datetime
    disponible: bool = True


class AppointmentCreate(BaseModel):
    """Schéma de création d'un RendezVous."""
    date_proposee: datetime
    lieu: Optional[str] = "en ligne"
    candidat_id: Optional[int] = None


class AppointmentUpdate(BaseModel):
    """Schéma de mise à jour d'un RendezVous."""
    date_proposee: Optional[datetime] = None
    status: Optional[str] = None
    lieu: Optional[str] = None


class AppointmentOutcomeRequest(BaseModel):
    """Schéma de saisie du résultat d'entretien par l'enseignant."""
    decision_finale: str = Field(..., description="Favorable, Défavorable")
    observations: str = Field(..., max_length=2000, description="Observations et compte-rendu de l'entretien")


class AppointmentRespondRequest(BaseModel):
    """Réponse du candidat à une invitation d'entretien (confirmer ou demander un report)."""
    action: str = Field(..., description="'confirm' ou 'reschedule'")
    proposed_date: Optional[str] = Field(None, max_length=100, description="Date/heure souhaitée en cas de report")
    motif: Optional[str] = Field(None, max_length=500, description="Motif du report")


class EntretienSummary(BaseModel):
    """Résumé de l'entretien associé au rendez-vous."""
    id: int
    avisEnseignant: Optional[str] = None
    notes: Optional[str] = None
    oriantationFinale: Optional[str] = None
    staut: Optional[str] = None

    class Config:
        from_attributes = True


class AppointmentResponse(BaseModel):
    """Schéma de réponse pour un RendezVous."""
    id: int
    candidat_id: int
    enseignant_id: Optional[int] = None
    enseignant_nom: Optional[str] = None
    dateHeure: Optional[datetime] = None
    statut: str
    salleOuLien: Optional[str] = None
    entretien: Optional[EntretienSummary] = None

    class Config:
        from_attributes = True
