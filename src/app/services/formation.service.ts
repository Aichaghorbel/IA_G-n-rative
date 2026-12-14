import { Injectable, inject, signal } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Router } from '@angular/router';
import { Observable, catchError, map, of } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export type FormationStatus = 'publie' | 'brouillon' | 'archive';

export interface MatiereDTO {
  id: number;
  nom: string;
  description?: string | null;
  coefficient: number;
  volumeHoraire: number;
}

export interface ProgrammeEtudeDTO {
  id: number;
  nom: string;
  description?: string | null;
  semestre: number;
  matieres: MatiereDTO[];
}

export interface SpecialiteDTO {
  id: number;
  nom: string;
  description?: string | null;
  contact?: string | null;
  tarifs?: TarifDTO[];
  programmes: ProgrammeEtudeDTO[];
}

export interface TarifDTO {
  id: number;
  formation_id?: number | null;
  specialite_id?: number | null;
  montant_9mois: number;
  type: string;
  Annee?: string | null;
  annee?: string | null;
  devise: string;
}

export interface EquivalenceDTO {
  id: number;
  desciption?: string | null;
  conditions?: string | null;
  formation_Origine: string;
}

export interface FormationItem {
  id: number;
  nom: string;
  universite: string;
  description: string;
  objectif?: string | null;
  duree: number;
  debouches?: string | null;
  conditionsAdmission?: string | null;
  prerequis?: string | null;
  statut_publication: FormationStatus;
  tarifs: TarifDTO[];
  equivalences: EquivalenceDTO[];
  specialites: SpecialiteDTO[];
}

export interface FormationPayload {
  nom: string;
  universite: string;
  description: string;
  objectif?: string | null;
  duree: number;
  debouches?: string | null;
  conditionsAdmission?: string | null;
  prerequis?: string | null;
  statut_publication: FormationStatus;
}

export interface TarifPayload {
  montant_9mois: number;
  type: string;
  Annee: string;
  devise: string;
  specialite_id?: number | null;
}

export interface SpecialitePayload {
  nom: string;
  description?: string | null;
  contact?: string | null;
}

export interface ProgrammePayload {
  nom: string;
  description?: string | null;
  semestre: number;
}

export interface MatierePayload {
  nom: string;
  description?: string | null;
  coefficient: number;
  volumeHoraire: number;
}

@Injectable({
  providedIn: 'root'
})
export class FormationService {
  private http = inject(HttpClient);
  private authService = inject(AuthService);
  private router = inject(Router);
  private readonly baseUrl = `${environment.apiUrl}/v1/formations`;

  lastError = signal<string | null>(null);

  private getAuthHeaders(): HttpHeaders {
    const token = sessionStorage.getItem('unihelp_token');
    return token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
  }

  private handleError<T>(err: any, fallback: T, defaultMsg: string): Observable<T> {
    if (err.status === 401) {
      this.authService.logout();
      this.router.navigate(['/login']);
      this.lastError.set('Votre session a expiré. Veuillez vous reconnecter.');
    } else if (err.status === 403) {
      this.lastError.set("Accès refusé. Rôle administrateur ou responsable requis.");
    } else {
      const apiMsg = err.error?.error?.message || err.error?.detail || defaultMsg;
      this.lastError.set(typeof apiMsg === 'string' ? apiMsg : defaultMsg);
    }
    return of(fallback);
  }

  getFormations(): Observable<FormationItem[] | null> {
    this.lastError.set(null);
    return this.http.get<FormationItem[]>(this.baseUrl, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(items => items || []),
      catchError(err => this.handleError<FormationItem[] | null>(err, null, 'Erreur lors du chargement des formations.'))
    );
  }

  getFormationById(id: number): Observable<FormationItem | null> {
    this.lastError.set(null);
    return this.http.get<FormationItem>(`${this.baseUrl}/${id}`, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<FormationItem | null>(err, null, 'Erreur lors du chargement de la formation.'))
    );
  }

  createFormation(payload: FormationPayload): Observable<FormationItem | null> {
    this.lastError.set(null);
    return this.http.post<FormationItem>(this.baseUrl, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<FormationItem | null>(err, null, 'Erreur lors de la création de la formation.'))
    );
  }

  updateFormation(id: number, payload: Partial<FormationPayload>): Observable<FormationItem | null> {
    this.lastError.set(null);
    return this.http.put<FormationItem>(`${this.baseUrl}/${id}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<FormationItem | null>(err, null, 'Erreur lors de la modification de la formation.'))
    );
  }

  deleteFormation(id: number): Observable<boolean> {
    this.lastError.set(null);
    return this.http.delete(`${this.baseUrl}/${id}`, {
      headers: this.getAuthHeaders(),
      observe: 'response'
    }).pipe(
      map(() => true),
      catchError(err => this.handleError<boolean>(err, false, 'Erreur lors de la suppression de la formation.'))
    );
  }

  // --- Tarifs ---
  createTarif(formationId: number, payload: TarifPayload): Observable<TarifDTO | null> {
    return this.http.post<TarifDTO>(`${this.baseUrl}/${formationId}/tarifs`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<TarifDTO | null>(err, null, 'Erreur lors de la création du tarif.'))
    );
  }

  createSpecialiteTarif(specialiteId: number, payload: TarifPayload): Observable<TarifDTO | null> {
    return this.http.post<TarifDTO>(`${this.baseUrl}/specialites/${specialiteId}/tarifs`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<TarifDTO | null>(err, null, 'Erreur lors de la création du tarif de la spécialité.'))
    );
  }

  updateTarif(tarifId: number, payload: Partial<TarifPayload>): Observable<TarifDTO | null> {
    return this.http.put<TarifDTO>(`${this.baseUrl}/tarifs/${tarifId}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<TarifDTO | null>(err, null, 'Erreur lors de la modification du tarif.'))
    );
  }

  deleteTarif(tarifId: number): Observable<boolean> {
    return this.http.delete(`${this.baseUrl}/tarifs/${tarifId}`, {
      headers: this.getAuthHeaders(),
      observe: 'response'
    }).pipe(
      map(() => true),
      catchError(err => this.handleError<boolean>(err, false, 'Erreur lors de la suppression du tarif.'))
    );
  }

  // --- Spécialités ---
  createSpecialite(formationId: number, payload: SpecialitePayload): Observable<SpecialiteDTO | null> {
    return this.http.post<SpecialiteDTO>(`${this.baseUrl}/${formationId}/specialites`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<SpecialiteDTO | null>(err, null, 'Erreur lors de la création de la spécialité.'))
    );
  }

  updateSpecialite(specialiteId: number, payload: Partial<SpecialitePayload>): Observable<SpecialiteDTO | null> {
    return this.http.put<SpecialiteDTO>(`${this.baseUrl}/specialites/${specialiteId}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<SpecialiteDTO | null>(err, null, 'Erreur lors de la modification de la spécialité.'))
    );
  }

  deleteSpecialite(specialiteId: number): Observable<boolean> {
    return this.http.delete(`${this.baseUrl}/specialites/${specialiteId}`, {
      headers: this.getAuthHeaders(),
      observe: 'response'
    }).pipe(
      map(() => true),
      catchError(err => this.handleError<boolean>(err, false, 'Erreur lors de la suppression de la spécialité.'))
    );
  }

  // --- Programmes d'étude ---
  createProgramme(specialiteId: number, payload: ProgrammePayload): Observable<ProgrammeEtudeDTO | null> {
    return this.http.post<ProgrammeEtudeDTO>(`${this.baseUrl}/specialites/${specialiteId}/programmes`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<ProgrammeEtudeDTO | null>(err, null, 'Erreur lors de la création du programme.'))
    );
  }

  updateProgramme(programmeId: number, payload: Partial<ProgrammePayload>): Observable<ProgrammeEtudeDTO | null> {
    return this.http.put<ProgrammeEtudeDTO>(`${this.baseUrl}/programmes/${programmeId}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<ProgrammeEtudeDTO | null>(err, null, 'Erreur lors de la modification du programme.'))
    );
  }

  deleteProgramme(programmeId: number): Observable<boolean> {
    return this.http.delete(`${this.baseUrl}/programmes/${programmeId}`, {
      headers: this.getAuthHeaders(),
      observe: 'response'
    }).pipe(
      map(() => true),
      catchError(err => this.handleError<boolean>(err, false, 'Erreur lors de la suppression du programme.'))
    );
  }

  // --- Matières ---
  createMatiere(programmeId: number, payload: MatierePayload): Observable<MatiereDTO | null> {
    return this.http.post<MatiereDTO>(`${this.baseUrl}/programmes/${programmeId}/matieres`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<MatiereDTO | null>(err, null, 'Erreur lors de la création de la matière.'))
    );
  }

  updateMatiere(matiereId: number, payload: Partial<MatierePayload>): Observable<MatiereDTO | null> {
    return this.http.put<MatiereDTO>(`${this.baseUrl}/matieres/${matiereId}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      catchError(err => this.handleError<MatiereDTO | null>(err, null, 'Erreur lors de la modification de la matière.'))
    );
  }

  deleteMatiere(matiereId: number): Observable<boolean> {
    return this.http.delete(`${this.baseUrl}/matieres/${matiereId}`, {
      headers: this.getAuthHeaders(),
      observe: 'response'
    }).pipe(
      map(() => true),
      catchError(err => this.handleError<boolean>(err, false, 'Erreur lors de la suppression de la matière.'))
    );
  }
}
