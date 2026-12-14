import { Injectable, inject, signal } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Router } from '@angular/router';
import { Observable, catchError, map, of } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export type DocumentStatus = 'Publié' | 'Brouillon' | 'Archivé';

export interface FormationOption {
  id: number;
  nom: string;
  universite: string;
}

export interface AdminDocument {
  id: number;
  title: string;
  description: string;
  category: string;
  formation: string;
  formationId?: number | null;
  parcoursId?: number | null;
  version: string;
  status: DocumentStatus;
  date: string;
  size: string;
  etablissement?: string;
}

export interface BackendDocumentResponse {
  id: number;
  filename?: string;
  nom?: string;
  description?: string | null;
  type?: string;
  categorie?: string;
  etablissement?: string;
  parcours_id?: number | null;
  formation_id?: number | null;
  size_bytes?: number;
  mime_type?: string;
  status?: string;
  statut_publication?: string;
  version?: string;
  chunks_count?: number;
  hash_content?: string;
  uploaded_by?: number | null;
  created_at?: string;
  indexed_at?: string | null;
}

@Injectable({
  providedIn: 'root'
})
export class DocumentService {
  private http = inject(HttpClient);
  private authService = inject(AuthService);
  private router = inject(Router);
  private readonly baseUrl = `${environment.apiUrl}/v1/documents`;
  private readonly formationsUrl = `${environment.apiUrl}/v1/formations`;
  lastError = signal<string | null>(null);
  formations = signal<FormationOption[]>([]);

  private getAuthHeaders(): HttpHeaders {
    const token = sessionStorage.getItem('unihelp_token');
    return token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
  }

  private formatBytes(bytes: number): string {
    if (!bytes || bytes <= 0) return '0.1 MB';
    const mb = bytes / (1024 * 1024);
    return `${Math.max(0.1, mb).toFixed(1)} MB`;
  }

  private mapStatusToBackend(status: DocumentStatus): string {
    if (status === 'Publié') return 'publie';
    if (status === 'Archivé') return 'archive';
    return 'brouillon';
  }

  private mapBackendStatus(status?: string): DocumentStatus {
    const s = (status || '').toLowerCase();
    if (s === 'indexed' || s === 'publié' || s === 'publie') return 'Publié';
    if (s === 'failed' || s === 'archivé' || s === 'archive') return 'Archivé';
    return 'Brouillon';
  }

  private mapBackendTypeToCategory(type?: string, categorie?: string): string {
    if (categorie) return categorie;
    if (type === 'fiche_faq' || type === 'brochure') return 'Guide';
    return 'Formation';
  }

  private getFormationById(formationId?: number | null, etablissement?: string): FormationOption | undefined {
    const list = this.formations();
    if (formationId) {
      const found = list.find(f => f.id === formationId);
      if (found) return found;
    }
    if (etablissement) {
      return list.find(f => f.universite === etablissement) || list[0];
    }
    return list[0];
  }

  getFormations(): Observable<FormationOption[]> {
    return this.http.get<any[]>(this.formationsUrl, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(items => {
        const mapped = (items || []).map(f => ({
          id: f.id,
          nom: f.nom,
          universite: f.universite || 'IIT'
        }));
        this.formations.set(mapped);
        return mapped;
      }),
      catchError(err => {
        console.warn('Impossible de charger les formations depuis le backend :', err);
        return of([]);
      })
    );
  }

  private mapFromBackend(doc: BackendDocumentResponse, fallback?: Partial<AdminDocument>): AdminDocument {
    const resolvedFormationId = doc.formation_id ?? doc.parcours_id ?? fallback?.formationId ?? fallback?.parcoursId ?? null;
    const matchedFormation = this.getFormationById(resolvedFormationId, doc.etablissement);
    return {
      id: doc.id,
      title: fallback?.title || doc.nom || doc.filename || 'Document',
      description: fallback?.description ?? doc.description ?? '',
      category: fallback?.category || this.mapBackendTypeToCategory(doc.type, doc.categorie),
      formation: fallback?.formation || matchedFormation?.nom || (resolvedFormationId ? `Formation #${resolvedFormationId}` : 'Non associée'),
      formationId: resolvedFormationId,
      parcoursId: resolvedFormationId,
      version: fallback?.version || doc.version || '1.0',
      status: fallback?.status || this.mapBackendStatus(doc.statut_publication || doc.status),
      date: doc.created_at ? new Date(doc.created_at).toLocaleDateString('fr-FR') : new Date().toLocaleDateString('fr-FR'),
      size: this.formatBytes(doc.size_bytes ?? 0),
      etablissement: doc.etablissement
    };
  }

  private handleUnauthorized(): void {
    this.authService.logout();
    this.router.navigate(['/login']);
  }

  getDocuments(): Observable<AdminDocument[] | null> {
    this.lastError.set(null);
    return this.http.get<BackendDocumentResponse[]>(this.baseUrl, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(docs =>
        docs
          .map(d => this.mapFromBackend(d))
          .sort((a, b) => b.id - a.id)
      ),
      catchError(err => {
        if (err?.status === 401 || err?.status === 403) {
          this.handleUnauthorized();
          this.lastError.set('Session expirée : veuillez vous reconnecter.');
        } else if (err?.status === 0) {
          this.lastError.set('Backend SmartCampus inaccessible sur http://localhost:8000.');
        } else {
          this.lastError.set(err?.error?.detail || 'Erreur lors du chargement des documents.');
        }
        console.warn('Impossible de récupérer les documents depuis le backend SmartCampus :', err);
        return of(null);
      })
    );
  }

  uploadDocument(
    file: File,
    meta: { title: string; description: string; category: string; formationId: number | null; formation: string; version: string; status: DocumentStatus }
  ): Observable<AdminDocument | null> {
    const matched = meta.formationId ? this.formations().find(f => f.id === meta.formationId) : undefined;
    const etablissement = matched?.universite || 'IIT';
    const docType = meta.category === 'Guide' ? 'brochure' : 'pdf_programme';

    const formData = new FormData();
    formData.append('file', file, file.name);
    formData.append('nom', meta.title);
    formData.append('description', meta.description || '');
    formData.append('categorie', meta.category);
    if (meta.formationId) {
      formData.append('formation_id', String(meta.formationId));
      formData.append('parcours_id', String(meta.formationId));
    }
    formData.append('statut_publication', this.mapStatusToBackend(meta.status));
    formData.append('doc_type', docType);
    formData.append('etablissement', etablissement);

    return this.http.post<BackendDocumentResponse>(this.baseUrl, formData, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(res => {
        this.lastError.set(null);
        return this.mapFromBackend(res, { ...meta, parcoursId: meta.formationId });
      }),
      catchError(err => {
        if (err?.status === 409) {
          this.lastError.set('Ce fichier a déjà été téléversé dans la base (doublon SHA-256).');
        } else if (err?.status === 401 || err?.status === 403) {
          this.handleUnauthorized();
          this.lastError.set('Session expirée : veuillez vous reconnecter.');
        } else if (err?.status === 0) {
          this.lastError.set('Backend SmartCampus inaccessible sur http://localhost:8000.');
        } else {
          const backendMsg =
            err?.error?.error?.details?.[0]?.issue ||
            err?.error?.error?.message ||
            err?.error?.detail;
          this.lastError.set(backendMsg || 'Erreur lors de l’ajout du document dans la base.');
        }
        console.warn('Échec du téléversement vers le backend SmartCampus :', err);
        return of(null);
      })
    );
  }

  updateDocument(
    id: number,
    meta: { title: string; description: string; category: string; formationId: number | null; formation: string; version: string; status: DocumentStatus }
  ): Observable<AdminDocument | null> {
    const payload: Record<string, any> = {
      nom: meta.title,
      description: meta.description || '',
      categorie: meta.category,
      statut_publication: this.mapStatusToBackend(meta.status)
    };
    if (meta.formationId) {
      payload['formation_id'] = meta.formationId;
    }

    return this.http.put<BackendDocumentResponse>(`${this.baseUrl}/${id}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(res => {
        this.lastError.set(null);
        return this.mapFromBackend(res, { ...meta, parcoursId: meta.formationId });
      }),
      catchError(err => {
        if (err?.status === 405) {
          this.lastError.set('La route PUT /api/v1/documents/{id} n’est pas encore active : redémarrez/reconstruisez le backend Docker.');
        } else if (err?.status === 401 || err?.status === 403) {
          this.handleUnauthorized();
          this.lastError.set('Session expirée : veuillez vous reconnecter.');
        } else if (err?.status === 0) {
          this.lastError.set('Backend SmartCampus inaccessible sur http://localhost:8000.');
        } else {
          const backendMsg =
            err?.error?.error?.details?.[0]?.issue ||
            err?.error?.error?.message ||
            err?.error?.detail;
          this.lastError.set(backendMsg || 'Erreur lors de la modification du document.');
        }
        console.warn('Échec de mise à jour sur le backend SmartCampus :', err);
        return of(null);
      })
    );
  }

  deleteDocument(id: number): Observable<boolean> {
    return this.http.delete(`${this.baseUrl}/${id}`, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(() => true),
      catchError(err => {
        if (err?.status === 401 || err?.status === 403) {
          this.handleUnauthorized();
        }
        console.warn('Échec de suppression sur le backend SmartCampus :', err);
        return of(false);
      })
    );
  }
}
