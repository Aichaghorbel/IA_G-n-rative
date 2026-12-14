import { Injectable, signal, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Router } from '@angular/router';
import { Observable, forkJoin, catchError, of, switchMap, throwError, map } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export interface Parcours {
  id: string;
  nom: string;
  universite: 'IIT' | 'ISB';
  type: 'Ingénierie' | 'Licence' | 'Master' | 'Management' | 'Architecture' | 'Préparatoire' | 'MBA';
  duree: string;
  description: string;
  debouches: string[];
  competences: string[];
  recommandePour: string[];
  placesDisponibles: number;
  specialites?: string[];
  tarifMinLabel?: string;
}

export interface QuestionQCM {
  id: number;
  universite: 'IIT' | 'ISB';
  question: string;
  domaine:
  | 'Logique & Math'
  | 'Algorithmique & Code'
  | 'Sciences & Technique'
  | 'Logique & Analyse'
  | 'Finance & Comptabilité'
  | 'Management & Stratégie';
  difficulte: 'Facile' | 'Moyen' | 'Difficile';
  options: string[];
  optionIds?: number[];
  bonneReponseIndex: number;
  explication: string;
}

export interface ResultatQCM {
  candidatId: string;
  candidatNom: string;
  date: string;
  scoreGlobal: number;
  scoreParDomaine: Record<string, number>;
  recommandationIA: string;
  filiereSuggeree: string;
  universiteSuggeree: 'IIT' | 'ISB';
  niveau: 'Débutant' | 'Intermédiaire' | 'Avancé' | 'Expert';
}

export interface Entretien {
  id: string;
  candidatId: string;
  candidatNom: string;
  candidatEmail: string;
  candidatPhone: string;
  date: string;
  heure: string;
  salleOuLien: string;
  enseignantNom: string;
  statut: 'Planifié' | 'Confirmé' | 'Reporté' | 'En cours' | 'Terminé' | 'Annulé';
  notesEntretien?: string;
  avisEnseignant?: 'Favorable' | 'Défavorable';
  orientationFinale?: string;
}

export interface CandidatOrientation {
  id: string;
  nom: string;
  email: string;
  phone: string;
  bac: string;
  universiteSouhaitee: 'IIT' | 'ISB';
  filiereSouhaitee: string;
  statutPreinscription: 'En attente' | 'Validée' | 'À compléter';
  statutOrientation: 'En attente QCM' | 'En attente entretien' | 'Orientation validée' | 'Orientation ajustée';
  orientationValidee?: string;
  ajustementMotif?: string;
  qcmPasse: boolean;
  scoreQcm?: number;
  niveauQcm?: string;
  dateQcm?: string;
  reponsesQcm?: Record<number, number>;
  recommandationIA?: string;
  recoFiliere?: string;
  recoMatch?: number;
  dateInscription: string;
}

export interface NotificationCandidat {
  id: string;
  titre: string;
  message: string;
  date: string;
  lue: boolean;
  type: 'rdv' | 'qcm' | 'orientation' | 'info';
}

export interface PublicCampusStats {
  schools_count: number;
  total_formations: number;
  iit_count: number;
  isb_count: number;
  rag_documents_count: number;
  rag_chunks_count: number;
  highlights: Array<{
    id: string;
    icon: string;
    title: string;
    summary: string;
    image: string;
    image_alt: string;
  }>;
  contact: {
    campus_label: string;
    adresse: string;
    telephone: string;
    email: string;
  };
}

@Injectable({
  providedIn: 'root'
})
export class OrientationService {
  private http = inject(HttpClient);
  private authService = inject(AuthService);
  private router = inject(Router);
  private readonly apiV1 = `${environment.apiUrl}/v1`;
  private currentPreregId: number | null = null;

  parcoursList = signal<Parcours[]>([]);
  candidats = signal<CandidatOrientation[]>([]);
  candidatsQcmPasse = signal<CandidatOrientation[]>([]);
  entretiens = signal<Entretien[]>([]);
  notifications = signal<NotificationCandidat[]>([]);
  dernierResultatQCM = signal<ResultatQCM | null>(null);
  selectedEntretienModal = signal<Entretien | null>(null);

  questionsIIT: QuestionQCM[] = [];
  questionsISB: QuestionQCM[] = [];

  constructor() {
    this.loadFormations();
  }

  private getValidToken(): string | null {
    return sessionStorage.getItem('unihelp_token');
  }

  private getAuthHeaders(): HttpHeaders {
    const token = this.getValidToken();
    return token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
  }

  getPublicCampusStats(): Observable<PublicCampusStats | null> {
    return this.http.get<PublicCampusStats>(`${this.apiV1}/stats/public`).pipe(
      catchError(() => of(null))
    );
  }

  private mapBackendStatutDossier(statut: string): CandidatOrientation['statutOrientation'] {
    const s = (statut || '').toUpperCase();
    if (s.includes('VALIDE') || s.includes('ADMIS') || s.includes('ORIENTATION_VALIDEE')) return 'Orientation validée';
    if (s.includes('AJUSTE')) return 'Orientation ajustée';
    if (s.includes('ENTRETIEN') || s.includes('QCM_FAIT') || s.includes('QCM_TERMINE') || s.includes('PREINSCRIT')) return 'En attente entretien';
    return 'En attente QCM';
  }

  private mapBackendAppointmentStatus(statut: string): Entretien['statut'] {
    const s = (statut || '').toLowerCase();
    if (s.includes('termin') || s.includes('clotur')) return 'Terminé';
    if (s.includes('annul')) return 'Annulé';
    if (s.includes('report') || s.includes('rapport')) return 'Reporté';
    if (s.includes('confirm')) return 'Confirmé';
    if (s.includes('cours')) return 'En cours';
    return 'Planifié';
  }

  private mapBackendCandidate(c: any): CandidatOrientation {
    const uni: 'IIT' | 'ISB' = c.universite === 'ISB' ? 'ISB' : 'IIT';
    const statutOrient = c.orientationStatut === 'Orientation ajustée'
      ? 'Orientation ajustée'
      : c.orientationStatut === 'Orientation validée'
        ? 'Orientation validée'
        : this.mapBackendStatutDossier(c.statut_dossier);
    return {
      id: String(c.id),
      nom: `${c.prenom || ''} ${c.nom || ''}`.trim() || c.email || `Candidat #${c.id}`,
      email: c.email || '',
      phone: c.telephone || '',
      bac: c.dernierDiplomeObtenu || c.niveau_etudes || '',
      universiteSouhaitee: uni,
      filiereSouhaitee: c.diplomeSouhaite || '',
      statutPreinscription: 'Validée',
      statutOrientation: statutOrient,
      orientationValidee: c.orientationValidee || undefined,
      qcmPasse: false,
      scoreQcm: undefined,
      dateInscription: c.created_at ? new Date(c.created_at).toLocaleDateString('fr-FR') : ''
    };
  }

  loadTeacherData(): void {
    if (!this.getValidToken()) {
      return;
    }

    const headers = this.getAuthHeaders();
    forkJoin({
      candidates: this.http.get<any[]>(`${this.apiV1}/candidates?orientes=false`, { headers }).pipe(
        catchError(err => {
          if (err?.status === 401 || err?.status === 403) {
            this.authService.logout();
            this.router.navigate(['/login']);
          }
          return of(null);
        })
      ),
      candidatesQcmPasse: this.http.get<any[]>(`${this.apiV1}/candidates?qcm_passe=true&orientes=false`, { headers }).pipe(
        catchError(() => of(null))
      ),
      appointments: this.http.get<any[]>(`${this.apiV1}/appointments`, { headers }).pipe(
        catchError(() => of(null))
      )
    }).subscribe(({ candidates, candidatesQcmPasse, appointments }) => {
      if (candidatesQcmPasse !== null) {
        this.candidatsQcmPasse.set(candidatesQcmPasse.map(c => this.mapBackendCandidate(c)));
      }
      if (candidates !== null) {
        const mappedCandidates: CandidatOrientation[] = candidates.map(c => this.mapBackendCandidate(c));
        this.candidats.set(mappedCandidates);

        mappedCandidates.forEach(cand => {
          this.http.get<any>(`${this.apiV1}/candidates/${cand.id}/summary`, { headers }).pipe(
            catchError(() => of(null))
          ).subscribe(summary => {
            if (summary && typeof summary.qcm_score === 'number') {
              this.candidats.update(list => list.map(item =>
                item.id === cand.id
                  ? {
                    ...item,
                    qcmPasse: true,
                    scoreQcm: Math.round(summary.qcm_score),
                    niveauQcm: summary.qcm_niveau || item.niveauQcm,
                    dateQcm: summary.qcm_date ? new Date(summary.qcm_date).toLocaleDateString('fr-FR') : item.dateQcm,
                    recommandationIA: summary.synthese_conversationnelle || item.recommandationIA,
                    filiereSouhaitee: summary.formations_ciblees?.[0] || item.filiereSouhaitee
                  }
                  : item
              ));
            }
          });
        });
      }

      if (appointments !== null) {
        const candList = this.candidats();
        const teacherName = this.authService.user()?.name || '';
        const mappedAppointments: Entretien[] = appointments.map(a => {
          const cand = candList.find(c => c.id === String(a.candidat_id));
          const dt = a.dateHeure ? new Date(a.dateHeure) : null;
          const ent = a.entretien;
          const avisRaw = (ent?.avisEnseignant || '').toLowerCase();
          const avis: Entretien['avisEnseignant'] =
            avisRaw.includes('défav') || avisRaw.includes('defav')
              ? 'Défavorable'
              : avisRaw.includes('fav')
                ? 'Favorable'
                : undefined;
          const statut = ent?.staut === 'Terminé'
            ? 'Terminé'
            : this.mapBackendAppointmentStatus(a.statut);

          return {
            id: String(a.id),
            candidatId: String(a.candidat_id),
            candidatNom: cand?.nom || `Candidat #${a.candidat_id}`,
            candidatEmail: cand?.email || '',
            candidatPhone: cand?.phone || '',
            date: dt ? dt.toISOString().split('T')[0] : '',
            heure: dt ? dt.toTimeString().slice(0, 5) : '09:00',
            salleOuLien: a.salleOuLien || 'En ligne',
            enseignantNom: teacherName,
            statut,
            avisEnseignant: avis,
            notesEntretien: ent?.notes || undefined,
            orientationFinale: ent?.oriantationFinale || undefined
          };
        });
        this.entretiens.set(mappedAppointments);
      }
    });
  }

  resolveFormationId(universite: 'IIT' | 'ISB', filiereName?: string): number {
    const list = this.parcoursList();
    if (filiereName) {
      const target = filiereName.trim().toLowerCase();
      const exact = list.find(p => p.nom.toLowerCase() === target && /^\d+$/.test(p.id));
      if (exact) return Number(exact.id);
      const partial = list.find(
        p => p.universite === universite && (p.nom.toLowerCase().includes(target) || target.includes(p.nom.toLowerCase())) && /^\d+$/.test(p.id)
      );
      if (partial) return Number(partial.id);
    }
    const byUni = list.find(p => p.universite === universite && /^\d+$/.test(p.id));
    if (byUni) return Number(byUni.id);
    return universite === 'ISB' ? 2 : 1;
  }

  loadFormations(): void {
    this.http.get<any[]>(`${this.apiV1}/formations`).pipe(
      catchError(() => of(null))
    ).subscribe(items => {
      if (items !== null) {
        const mapped: Parcours[] = items.map(f => {
          const uni: 'IIT' | 'ISB' = f.universite === 'ISB' ? 'ISB' : 'IIT';
          const nomLower = (f.nom || '').toLowerCase();
          let type: Parcours['type'] = 'Ingénierie';
          if (
            nomLower.includes('préparatoire') ||
            nomLower.includes('preparatoire') ||
            nomLower.includes('pépartoire') ||
            nomLower.includes('prepa')
          ) {
            type = 'Préparatoire';
          } else if (nomLower.includes('licence')) type = 'Licence';
          else if (nomLower.includes('mba')) type = 'MBA';
          else if (nomLower.includes('master') || nomLower.includes('mastère')) type = 'Master';
          else if (nomLower.includes('architecture')) type = 'Architecture';

          const specialites: string[] = Array.isArray(f.specialites)
            ? f.specialites.map((s: any) => String(s?.nom || '').trim()).filter(Boolean)
            : [];

          const allTarifs: any[] = [
            ...(Array.isArray(f.tarifs) ? f.tarifs : []),
            ...(Array.isArray(f.specialites)
              ? f.specialites.flatMap((s: any) => (Array.isArray(s?.tarifs) ? s.tarifs : []))
              : [])
          ];
          const nationalTarif = allTarifs.find(
            t => String(t?.type || '').toLowerCase().includes('national') && Number(t?.montant_9mois) > 0
          ) ?? allTarifs.find(t => Number(t?.montant_9mois) > 0);
          const tarifMinLabel = nationalTarif
            ? `${Math.round(Number(nationalTarif.montant_9mois)).toLocaleString('fr-FR')} ${nationalTarif.devise || 'DT'}/an`
            : undefined;

          return {
            id: String(f.id),
            nom: f.nom,
            universite: uni,
            type,
            duree: f.duree ? `${f.duree} ans` : '',
            description: f.description || f.objectif || '',
            debouches: f.debouches ? String(f.debouches).split(',').map((s: string) => s.trim()).filter(Boolean) : [],
            competences: f.prerequis ? String(f.prerequis).split(',').map((s: string) => s.trim()).filter(Boolean) : [],
            recommandePour: f.conditionsAdmission ? [f.conditionsAdmission] : [],
            placesDisponibles: 0,
            specialites,
            tarifMinLabel,
          };
        });
        this.parcoursList.set(mapped);
      }
    });
  }

  loadStudentData(): void {
    if (!this.getValidToken()) {
      return;
    }

    const headers = this.getAuthHeaders();
    forkJoin({
      me: this.http.get<any>(`${this.apiV1}/candidates/me`, { headers }).pipe(
        catchError(err => {
          if (err?.status === 401 || err?.status === 403) {
            this.authService.logout();
            this.router.navigate(['/login']);
          }
          return of(null);
        })
      ),
      appointments: this.http.get<any[]>(`${this.apiV1}/appointments/me`, { headers }).pipe(
        catchError(() => of(null))
      ),
      recommendations: this.http.get<any[]>(`${this.apiV1}/recommendations/me`, { headers }).pipe(
        catchError(() => of(null))
      ),
      notifications: this.http.get<any[]>(`${this.apiV1}/notifications`, { headers }).pipe(
        catchError(() => of(null))
      )
    }).subscribe(({ me, appointments, recommendations, notifications }) => {
      this.hydrateStudentData({ me, appointments, recommendations, notifications });
    });
  }

  hydrateStudentData(data: {
    me: any;
    appointments: any[] | null;
    recommendations: any[] | null;
    notifications: any[] | null;
  }): void {
    const { me, appointments, recommendations, notifications } = data;
    if (me) {
      this.currentPreregId = me.preregistration_id ? Number(me.preregistration_id) : null;
      const uni: 'IIT' | 'ISB' = me.universite === 'ISB' ? 'ISB' : 'IIT';
      const statutOrient = me.orientationStatut === 'Orientation ajustée'
        ? 'Orientation ajustée'
        : me.orientationStatut === 'Orientation validée'
          ? 'Orientation validée'
          : this.mapBackendStatutDossier(me.statut_dossier);
      const topReco = recommendations && recommendations.length > 0 ? recommendations[0] : null;
      const hasQcmScore = typeof me.qcm_score === 'number';
      const hasPrereg = Boolean(me.preregistration_id || me.diplomeSouhaite);
      const preregStatut: CandidatOrientation['statutPreinscription'] =
        (me.preinscription_statut || '').toLowerCase().includes('refus')
          ? 'À compléter'
          : hasPrereg
            ? 'Validée'
            : 'En attente';

      const mappedMe: CandidatOrientation = {
        id: String(me.id),
        nom: `${me.prenom || ''} ${me.nom || ''}`.trim() || me.email || 'Candidat',
        email: me.email || '',
        phone: me.telephone || '',
        bac: me.dernierDiplomeObtenu || me.niveau_etudes || '',
        universiteSouhaitee: uni,
        filiereSouhaitee: me.diplomeSouhaite || '',
        statutPreinscription: preregStatut,
        statutOrientation: statutOrient,
        orientationValidee: me.orientationValidee || undefined,
        qcmPasse: hasQcmScore || statutOrient !== 'En attente QCM',
        scoreQcm: hasQcmScore ? Math.round(me.qcm_score) : undefined,
        niveauQcm: me.qcm_niveau || undefined,
        dateQcm: me.qcm_date ? new Date(me.qcm_date).toLocaleDateString('fr-FR') : undefined,
        recoFiliere: topReco?.formation_nom || me.diplomeSouhaite || undefined,
        recoMatch: topReco?.score ? Math.round(topReco.score * 100) : undefined,
        recommandationIA: topReco?.justification || undefined,
        dateInscription: me.created_at ? new Date(me.created_at).toLocaleDateString('fr-FR') : ''
      };
      this.candidats.set([mappedMe]);

      if (hasQcmScore) {
        this.dernierResultatQCM.set({
          candidatId: String(me.id),
          candidatNom: mappedMe.nom,
          date: mappedMe.dateQcm || new Date().toLocaleDateString('fr-FR'),
          scoreGlobal: Math.round(me.qcm_score),
          scoreParDomaine: {},
          recommandationIA: topReco?.justification || `Évaluation enregistrée sur SmartCampus (score ${Math.round(me.qcm_score)}%).`,
          filiereSuggeree: topReco?.formation_nom || me.diplomeSouhaite || '',
          universiteSuggeree: uni,
          niveau: (me.qcm_niveau || (me.qcm_score >= 70 ? 'Avancé' : me.qcm_score >= 40 ? 'Intermédiaire' : 'Débutant')) as ResultatQCM['niveau']
        });
      }
    }

    if (appointments !== null) {
      const meCand = this.candidats()[0];
      const mappedApts: Entretien[] = appointments.map(a => {
        const dt = a.dateHeure ? new Date(a.dateHeure) : null;
        const enseignantObj = a.enseignant;
        const enseignantFullName = enseignantObj
          ? `${enseignantObj.prenom || ''} ${enseignantObj.nom || ''}`.trim()
          : '';
        const enseignantNom =
          a.enseignant_nom ||
          a.enseignantNom ||
          enseignantFullName ||
          a.entretien?.enseignantNom ||
          'Enseignant affecté';

        return {
          id: String(a.id),
          candidatId: String(a.candidat_id),
          candidatNom: meCand?.nom || this.authService.user()?.name || 'Candidat',
          candidatEmail: meCand?.email || this.authService.user()?.email || '',
          candidatPhone: meCand?.phone || '',
          date: dt ? dt.toISOString().split('T')[0] : '',
          heure: dt ? dt.toTimeString().slice(0, 5) : '09:00',
          salleOuLien: a.salleOuLien || 'En ligne',
          enseignantNom,
          statut: this.mapBackendAppointmentStatus(a.statut)
        };
      });
      this.entretiens.set(mappedApts);
    }

    if (notifications !== null) {
      this.notifications.set(this.mapBackendNotifications(notifications));
    }
  }

  private mapBackendNotifications(notifications: any[]): NotificationCandidat[] {
    return (notifications || []).map(n => {
      const rawContent = n.contenu || n.message || '';
      let titre = n.title || n.type || 'Notification';
      let message = rawContent;
      const sepIdx = rawContent.indexOf(': ');
      if (sepIdx > 0 && sepIdx < 80) {
        titre = rawContent.slice(0, sepIdx);
        message = rawContent.slice(sepIdx + 2);
      }
      const lower = `${titre} ${message} ${n.type || ''}`.toLowerCase();
      const type: NotificationCandidat['type'] =
        lower.includes('entretien') || lower.includes('rendez-vous') || lower.includes('report')
          ? 'rdv'
          : lower.includes('qcm')
            ? 'qcm'
            : lower.includes('orientation')
              ? 'orientation'
              : 'info';
      return {
        id: String(n.id),
        titre,
        message,
        date: n.dateEnvoi ? new Date(n.dateEnvoi).toLocaleDateString('fr-FR') : '',
        lue: Boolean(n.lue ?? n.is_read ?? false),
        type
      };
    });
  }

  loadMyNotifications(): void {
    if (!this.getValidToken()) {
      return;
    }
    this.http.get<any[]>(`${this.apiV1}/notifications`, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null))).subscribe(notifs => {
      if (notifs !== null) {
        this.notifications.set(this.mapBackendNotifications(notifs));
      }
    });
  }

  respondToAppointment(
    appointmentId: string,
    action: 'confirm' | 'reschedule',
    proposedDate?: string,
    motif?: string
  ): Observable<any> {
    if (!this.getValidToken() || !/^\d+$/.test(appointmentId)) {
      return of(null);
    }
    return this.http.post<any>(
      `${this.apiV1}/appointments/${appointmentId}/respond`,
      {
        action,
        proposed_date: proposedDate || null,
        motif: motif || null
      },
      { headers: this.getAuthHeaders() }
    ).pipe(
      map(res => {
        if (res) {
          const newStatut = this.mapBackendAppointmentStatus(res.statut);
          this.entretiens.update(list => list.map(e =>
            e.id === appointmentId ? { ...e, statut: newStatut } : e
          ));
          const current = this.selectedEntretienModal();
          if (current && current.id === appointmentId) {
            this.selectedEntretienModal.set({ ...current, statut: newStatut });
          }
        }
        return res;
      }),
      catchError(() => of(null))
    );
  }

  getMyCandidateProfile() {
    if (!this.getValidToken()) {
      return of(null);
    }
    return this.http.get<any>(`${this.apiV1}/candidates/me`, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  updateMyCandidateProfile(payload: Record<string, any>) {
    if (!this.getValidToken()) {
      return of(null);
    }
    return this.http.patch<any>(`${this.apiV1}/candidates/me/profile`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  createPreregistrationBackend(formationId: number, consentRgpd = true) {
    const userToken = this.getValidToken();
    const isRealUserToken = Boolean(userToken);
    const visitorToken = sessionStorage.getItem('smartcampus_visitor_token');

    const token$ = isRealUserToken
      ? of(userToken)
      : visitorToken
        ? of(visitorToken)
        : this.http.post<{ session_token: string }>(`${this.apiV1}/auth/sessions/anonymous`, {}).pipe(
          map(res => {
            if (res?.session_token) {
              sessionStorage.setItem('smartcampus_visitor_token', res.session_token);
              return res.session_token;
            }
            return null;
          }),
          catchError(() => of(null))
        );

    return token$.pipe(
      switchMap(tok => {
        const headers = tok ? new HttpHeaders({ Authorization: `Bearer ${tok}` }) : new HttpHeaders();
        return this.http.post<any>(`${this.apiV1}/preregistrations`, {
          formation_id: formationId,
          consent_rgpd: consentRgpd
        }, { headers });
      }),
      map(res => {
        if (res?.id) {
          this.currentPreregId = Number(res.id);
        }
        return res;
      }),
      catchError(() => of(null))
    );
  }

  decidePreregistrationBackend(preregId: number, statut: 'accepté' | 'refusé', nouvelleFormationId?: number) {
    const payload: Record<string, any> = { statut };
    if (nouvelleFormationId) {
      payload['nouvelle_formation_id'] = nouvelleFormationId;
    }
    return this.http.post<any>(`${this.apiV1}/preregistrations/${preregId}/decision`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  getAppointmentSlots(enseignantId?: number) {
    const url = enseignantId
      ? `${this.apiV1}/appointments/slots?enseignant_id=${enseignantId}`
      : `${this.apiV1}/appointments/slots`;
    return this.http.get<any[]>(url, { headers: this.getAuthHeaders() }).pipe(
      catchError(() => of([]))
    );
  }

  createAppointmentBackend(dateProposeeIso: string, lieu = 'En ligne') {
    return this.http.post<any>(`${this.apiV1}/appointments`, {
      date_proposee: dateProposeeIso,
      lieu
    }, { headers: this.getAuthHeaders() }).pipe(catchError(() => of(null)));
  }

  updateAppointmentBackend(appointmentId: number, payload: { date_proposee?: string; status?: string; lieu?: string }) {
    return this.http.patch<any>(`${this.apiV1}/appointments/${appointmentId}`, payload, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  acceptRecommendation(recId: number) {
    return this.http.post<any>(`${this.apiV1}/recommendations/${recId}/accept`, {}, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  rejectRecommendation(recId: number) {
    return this.http.post<any>(`${this.apiV1}/recommendations/${recId}/reject`, {}, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  adjustRecommendation(recId: number, nouvelleFormationId: number, justification: string) {
    return this.http.patch<any>(`${this.apiV1}/recommendations/${recId}`, {
      nouvelle_formation_id: nouvelleFormationId,
      justification
    }, { headers: this.getAuthHeaders() }).pipe(catchError(() => of(null)));
  }

  getAdminCandidates(orientes?: boolean) {
    if (!this.getValidToken()) {
      return of(null);
    }
    const params: Record<string, string> = {};
    if (orientes !== undefined) {
      params['orientes'] = String(orientes);
    }
    return this.http.get<any[]>(`${this.apiV1}/candidates`, {
      headers: this.getAuthHeaders(),
      params
    }).pipe(catchError(() => of(null)));
  }

  getQcmResults(): Observable<CandidatOrientation[] | null> {
    if (!this.getValidToken()) {
      return of(null);
    }
    return this.http.get<any[]>(`${this.apiV1}/qcm/results`, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(items => (items || []).map(item => ({
        id: String(item.candidat_id ?? item.qcm_id),
        nom: item.nom || `Candidat #${item.candidat_id ?? item.qcm_id}`,
        email: item.email || '',
        phone: item.phone || '',
        bac: item.bac || '',
        universiteSouhaitee: item.universite === 'ISB' ? 'ISB' : 'IIT',
        filiereSouhaitee: item.filiereSouhaitee || '',
        statutPreinscription: 'Validée',
        statutOrientation: 'En attente entretien',
        qcmPasse: true,
        scoreQcm: typeof item.score === 'number' ? Math.round(item.score) : undefined,
        niveauQcm: item.niveau || undefined,
        dateQcm: item.datePassation ? new Date(item.datePassation).toLocaleDateString('fr-FR') : '',
        recommandationIA: item.recommandationIA || undefined,
        dateInscription: item.datePassation ? new Date(item.datePassation).toLocaleDateString('fr-FR') : ''
      } as CandidatOrientation))),
      catchError(err => {
        if (err?.status === 401 || err?.status === 403) {
          this.authService.logout();
          this.router.navigate(['/login']);
        }
        return of(null);
      })
    );
  }

  getCandidateQcmDetail(candidateId: string): Observable<{ questions: QuestionQCM[]; answers: Record<number, number> } | null> {
    if (!this.getValidToken() || !/^\d+$/.test(candidateId)) {
      return of(null);
    }
    return this.http.get<any>(`${this.apiV1}/qcm/candidate/${candidateId}`, {
      headers: this.getAuthHeaders()
    }).pipe(
      map(res => {
        if (!res || !Array.isArray(res.questions) || res.questions.length === 0) {
          return null;
        }
        const letters = ['A', 'B', 'C', 'D', 'E', 'F'];
        const answers: Record<number, number> = {};
        const questions: QuestionQCM[] = res.questions.map((q: any) => {
          const reps = Array.isArray(q.reponses) ? q.reponses : [];
          const optCount = Math.max(reps.length, 1);
          const options = reps.length > 0
            ? reps.map((r: any, i: number) => String(r?.contenu || `Option ${letters[i] || (i + 1)}`))
            : letters.slice(0, 4).map(l => `Option ${l}`);
          const rawCorrect = typeof q.correctReponse === 'number' ? q.correctReponse - 1 : 0;
          const bonneReponseIndex = Math.max(0, Math.min(options.length - 1, rawCorrect));

          const selectedIdx = reps.findIndex((r: any) => r.estSelectionne === true);
          if (selectedIdx >= 0) {
            answers[q.id] = selectedIdx;
          }

          return {
            id: q.id,
            question: q.contenu,
            options,
            optionIds: reps.map((r: any) => Number(r.id)).filter((id: number) => !Number.isNaN(id)),
            bonneReponseIndex,
            domaine: q.categorie || 'Général',
            difficulte: q.niveau || 'Moyen',
            explication: `Réponse attendue en base : ${options[bonneReponseIndex]}`
          } as QuestionQCM;
        });
        return { questions, answers };
      }),
      catchError(() => of(null))
    );
  }

  autoAssignCandidate(candidateId: number) {
    return this.http.post<any>(`${this.apiV1}/candidates/${candidateId}/auto-assign`, {}, {
      headers: this.getAuthHeaders()
    }).pipe(catchError(() => of(null)));
  }

  assignTeacherToCandidate(candidateId: number, enseignantId: number, motif?: string) {
    return this.http.patch<any>(`${this.apiV1}/candidates/${candidateId}/assign`, {
      enseignant_id: enseignantId,
      motif
    }, { headers: this.getAuthHeaders() }).pipe(catchError(() => of(null)));
  }

  startOrLoadBackendQcm(universite: 'IIT' | 'ISB', filiereSouhaitee?: string) {
    if (!this.getValidToken()) {
      return throwError(() => new Error('Authentification requise pour accéder au QCM.'));
    }

    const headers = this.getAuthHeaders();

    return this.getMyCandidateProfile().pipe(
      switchMap(me => {
        if (me?.qcm_id) {
          return this.http.get<any>(`${this.apiV1}/qcm/${me.qcm_id}`, { headers });
        }
        const existingPreregId = Number(me?.preregistration_id || this.currentPreregId || 0);
        const resolvedFormationId = this.resolveFormationId(universite, filiereSouhaitee || me?.diplomeSouhaite);

        const ensurePrereg$ = existingPreregId > 0
          ? of(existingPreregId)
          : this.http.post<any>(`${this.apiV1}/preregistrations`, {
            formation_id: resolvedFormationId,
            consent_rgpd: true
          }, { headers }).pipe(
            map(prereg => {
              this.currentPreregId = Number(prereg.id);
              return prereg.id as number;
            })
          );

        return ensurePrereg$.pipe(
          switchMap(preregId =>
            this.http.post<any>(`${this.apiV1}/qcm?preinscription_id=${preregId}`, {}, { headers }).pipe(
              catchError(err => {
                const existingQcmId = err?.error?.error?.details?.qcm_id || err?.error?.details?.qcm_id;
                if (err?.status === 409 && existingQcmId) {
                  return this.http.get<any>(`${this.apiV1}/qcm/${existingQcmId}`, { headers });
                }
                return throwError(() => err);
              })
            )
          )
        );
      }),
      switchMap(qcmRes => {
        if (!qcmRes || !qcmRes.questions) {
          return throwError(() => new Error('Aucune question retournée par le serveur QCM.'));
        }
        const hasScore = qcmRes.score !== null && qcmRes.score !== undefined;
        const result$ = hasScore
          ? this.http.get<any>(`${this.apiV1}/qcm/${qcmRes.id}/result`, { headers }).pipe(catchError(() => of(null)))
          : of(null);

        return result$.pipe(
          map(savedResult => {
            const letters = ['A', 'B', 'C', 'D', 'E', 'F'];
            const mappedQuestions: QuestionQCM[] = qcmRes.questions.map((q: any) => {
              const reps = Array.isArray(q.reponses) ? q.reponses : [];
              const options = reps.length > 0
                ? reps.map((r: any, idx: number) => String(r?.contenu || `Option ${letters[idx] || (idx + 1)}`))
                : letters.slice(0, 4).map(l => `Option ${l}`);
              const optionIds = reps.map((r: any) => Number(r.id)).filter((id: number) => !Number.isNaN(id));

              return {
                id: q.id,
                universite,
                question: q.contenu,
                domaine: (q.categorie || 'Algorithmique & Code') as any,
                difficulte: (q.niveau || 'Intermédiaire') as any,
                options,
                optionIds,
                bonneReponseIndex: 0,
                explication: ''
              };
            });

            const details = savedResult?.details || {};
            return {
              qcmId: qcmRes.id as number,
              score: qcmRes.score as number | null,
              niveau: qcmRes.niveau as string | null,
              datePassation: qcmRes.datePassation as string | null,
              scoreParDomaine: (details.score_par_domaine || {}) as Record<string, number>,
              filiereSuggeree: (details.filiere_suggeree || '') as string,
              universiteSuggeree: (details.universite_suggeree === 'ISB' ? 'ISB' : universite) as 'IIT' | 'ISB',
              recommandationIA: (details.recommandation_ia || '') as string,
              questions: mappedQuestions
            };
          })
        );
      }),
      catchError(err => {
        if (err?.status === 401 || err?.status === 403) {
          this.authService.logout();
          this.router.navigate(['/login']);
        }
        return throwError(() => err);
      })
    );
  }

  submitBackendQcmAnswers(
    qcmId: number,
    reponses: Record<number, number>,
    questions: QuestionQCM[],
    nomCandidat: string,
    universite: 'IIT' | 'ISB'
  ) {
    const headers = this.getAuthHeaders();
    const payload = {
      reponses: questions.map(q => {
        const selectedIdx = reponses[q.id];
        const reponseId = selectedIdx !== undefined ? q.optionIds?.[selectedIdx] : undefined;
        return {
          question_id: q.id,
          reponse_id: reponseId ?? null,
          selected_index: selectedIdx !== undefined ? selectedIdx : null,
          estSelectionne: selectedIdx !== undefined
        };
      })
    };

    return this.http.post<any>(`${this.apiV1}/qcm/${qcmId}/answers`, payload, { headers }).pipe(
      map(res => {
        const details = res?.details || {};
        const score = Math.round(res?.score ?? 0);
        const niveau = (res?.niveau || (score >= 70 ? 'Avancé' : score >= 40 ? 'Intermédiaire' : 'Débutant')) as ResultatQCM['niveau'];
        const uniRes: 'IIT' | 'ISB' = details.universite_suggeree === 'ISB' ? 'ISB' : (details.universite_suggeree === 'IIT' ? 'IIT' : universite);
        const resultat: ResultatQCM = {
          candidatId: this.authService.user()?.id || '',
          candidatNom: nomCandidat,
          date: res?.datePassation ? new Date(res.datePassation).toLocaleDateString('fr-FR') : new Date().toLocaleDateString('fr-FR'),
          scoreGlobal: score,
          scoreParDomaine: (details.score_par_domaine || {}) as Record<string, number>,
          recommandationIA: details.recommandation_ia || `Évaluation enregistrée sur SmartCampus (score ${score}%).`,
          filiereSuggeree: details.filiere_suggeree || '',
          universiteSuggeree: uniRes,
          niveau
        };
        this.dernierResultatQCM.set(resultat);
        return resultat;
      }),
      catchError(err => {
        if (err?.status === 401 || err?.status === 403) {
          this.authService.logout();
          this.router.navigate(['/login']);
        }
        return throwError(() => err);
      })
    );
  }

  get questionsQCM(): QuestionQCM[] {
    return [...this.questionsIIT, ...this.questionsISB];
  }

  getQuestionsForUniversite(uni: 'IIT' | 'ISB'): QuestionQCM[] {
    return uni === 'ISB' ? this.questionsISB : this.questionsIIT;
  }

  getModulesForUniversite(uni: 'IIT' | 'ISB'): { key: string; label: string }[] {
    if (uni === 'ISB') {
      return [
        { key: 'Logique & Analyse', label: 'Logique & Analyse' },
        { key: 'Finance & Comptabilité', label: 'Finance & Compta' },
        { key: 'Management & Stratégie', label: 'Management & Stratégie' }
      ];
    }
    return [
      { key: 'Logique & Math', label: 'Logique & Math' },
      { key: 'Algorithmique & Code', label: 'Algo & Code' },
      { key: 'Sciences & Technique', label: 'Sciences & Tech' }
    ];
  }

  ouvrirModalEntretien(entretien?: Entretien | null) {
    if (entretien) {
      this.selectedEntretienModal.set(entretien);
    } else {
      const list = this.entretiens();
      this.selectedEntretienModal.set(list[0] || null);
    }
  }

  fermerModalEntretien() {
    this.selectedEntretienModal.set(null);
  }

  enregistrerPreinscription(data: {
    nom: string;
    email: string;
    phone: string;
    bac: string;
    universite: 'IIT' | 'ISB';
    filiere: string;
  }) {
    const formationMatch = this.parcoursList().find(
      p => p.nom.toLowerCase() === data.filiere.toLowerCase() || p.universite === data.universite
    );
    const formationId = formationMatch && /^\d+$/.test(formationMatch.id) ? Number(formationMatch.id) : (data.universite === 'ISB' ? 2 : 1);
    this.createPreregistrationBackend(formationId, true).subscribe(() => {
      this.loadStudentData();
    });
  }

  validerOrientation(candidatId: string, filiereChoisie: string) {
    this.candidats.update(list => list.map(c => {
      if (c.id === candidatId) {
        return {
          ...c,
          statutOrientation: 'Orientation validée',
          orientationValidee: filiereChoisie
        };
      }
      return c;
    }));

    if (this.getValidToken() && /^\d+$/.test(candidatId)) {
      this.http.post(
        `${this.apiV1}/candidates/${candidatId}/validate-orientation`,
        {
          filiere: filiereChoisie,
          statut: 'validée'
        },
        { headers: this.getAuthHeaders() }
      ).pipe(catchError(() => of(null))).subscribe();
    }
  }

  ajusterOrientation(candidatId: string, nouvelleFiliere: string, motif: string) {
    this.candidats.update(list => list.map(c => {
      if (c.id === candidatId) {
        return {
          ...c,
          statutOrientation: 'Orientation ajustée',
          orientationValidee: nouvelleFiliere,
          ajustementMotif: motif
        };
      }
      return c;
    }));

    if (this.getValidToken() && /^\d+$/.test(candidatId)) {
      this.http.post(
        `${this.apiV1}/candidates/${candidatId}/validate-orientation`,
        {
          filiere: nouvelleFiliere,
          statut: 'ajustée',
          motif
        },
        { headers: this.getAuthHeaders() }
      ).pipe(catchError(() => of(null))).subscribe();
    }
  }

  planifierEntretien(candidat: CandidatOrientation, date: string, heure: string, lieu: string, enseignant: string) {
    if (!this.getValidToken() || !/^\d+$/.test(candidat.id)) {
      return;
    }

    const tempId = 'temp-' + Date.now();
    const optimistic: Entretien = {
      id: tempId,
      candidatId: candidat.id,
      candidatNom: candidat.nom,
      candidatEmail: candidat.email,
      candidatPhone: candidat.phone,
      date,
      heure,
      salleOuLien: lieu,
      enseignantNom: enseignant,
      statut: 'Planifié'
    };
    this.entretiens.update(list => [optimistic, ...list]);

    const dateIso = `${date}T${heure || '09:00'}:00`;
    this.http.post<any>(
      `${this.apiV1}/appointments`,
      {
        candidat_id: Number(candidat.id),
        date_proposee: dateIso,
        lieu: lieu || 'en ligne'
      },
      { headers: this.getAuthHeaders() }
    ).pipe(catchError(() => of(null))).subscribe(res => {
      if (res && res.id) {
        this.entretiens.update(list => list.map(e =>
          e.id === tempId
            ? { ...e, id: String(res.id), statut: this.mapBackendAppointmentStatus(res.statut) }
            : e
        ));
      } else {
        this.loadTeacherData();
      }
    });
  }

  conclureEntretien(entretienId: string, avis: 'Favorable' | 'Défavorable', notes: string, orientationFinale: string) {
    let candId = '';
    this.entretiens.update(list => list.map(e => {
      if (e.id === entretienId) {
        candId = e.candidatId;
        return {
          ...e,
          statut: 'Terminé',
          avisEnseignant: avis,
          notesEntretien: notes,
          orientationFinale: avis === 'Favorable' ? orientationFinale : undefined
        };
      }
      return e;
    }));

    if (candId && avis === 'Favorable') {
      this.validerOrientation(candId, orientationFinale);
    }

    if (this.getValidToken() && /^\d+$/.test(entretienId)) {
      this.http.post(
        `${this.apiV1}/appointments/${entretienId}/outcome`,
        {
          decision_finale: avis === 'Favorable' ? 'admis' : 'defavorable',
          observations: notes || `Orientation finale : ${orientationFinale}`
        },
        { headers: this.getAuthHeaders() }
      ).pipe(catchError(() => of(null))).subscribe();
    }
  }

  marquerNotifLue(id: string) {
    this.notifications.update(list => list.map(notif => notif.id === id ? { ...notif, lue: true } : notif));
    if (this.getValidToken() && /^\d+$/.test(id)) {
      this.http.patch(`${this.apiV1}/notifications/${id}/read`, {}, {
        headers: this.getAuthHeaders()
      }).pipe(catchError(() => of(null))).subscribe();
    }
  }

  marquerToutesNotifsLues() {
    const unreadIds = this.notifications().filter(n => !n.lue && /^\d+$/.test(n.id)).map(n => n.id);
    this.notifications.update(list => list.map(n => ({ ...n, lue: true })));
    if (this.getValidToken()) {
      unreadIds.forEach(id => {
        this.http.patch(`${this.apiV1}/notifications/${id}/read`, {}, {
          headers: this.getAuthHeaders()
        }).pipe(catchError(() => of(null))).subscribe();
      });
    }
  }
}
