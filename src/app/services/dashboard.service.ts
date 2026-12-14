import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, catchError, forkJoin, map, of } from 'rxjs';
import { environment } from '../../environments/environment';

@Injectable({
  providedIn: 'root'
})
export class DashboardService {
  private http = inject(HttpClient);
  private readonly apiV1 = `${environment.apiUrl}/v1`;

  private getAuthHeaders(): HttpHeaders {
    const token = sessionStorage.getItem('unihelp_token');
    return token
      ? new HttpHeaders({ Authorization: `Bearer ${token}` })
      : new HttpHeaders();
  }

  private hasBackendToken(): boolean {
    return Boolean(sessionStorage.getItem('unihelp_token'));
  }

  getStudentDashboard(): Observable<any> {
    if (!this.hasBackendToken()) return of(null);
    const headers = this.getAuthHeaders();
    return forkJoin({
      profile: this.http.get<any>(`${this.apiV1}/candidates/me`, { headers }).pipe(catchError(() => of(null))),
      appointments: this.http.get<any[]>(`${this.apiV1}/appointments/me`, { headers }).pipe(catchError(() => of([]))),
      conversations: this.http.get<any[]>(`${this.apiV1}/conversations`, { headers }).pipe(catchError(() => of([]))),
      recommendations: this.http.get<any[]>(`${this.apiV1}/recommendations/me`, { headers }).pipe(catchError(() => of([]))),
      notifications: this.http.get<any[]>(`${this.apiV1}/notifications`, { headers }).pipe(catchError(() => of([])))
    }).pipe(
      map(({ profile, appointments, conversations, recommendations, notifications }) => {
        if (!profile) return null;

        const convCount = conversations.length;
        const recoCount = recommendations.length;
        const aptCount = appointments.length;
        const qcmCount = typeof profile.qcm_score === 'number' ? 1 : 0;

        const progressionData = [
          { name: 'Conversations IA', value: convCount },
          { name: 'Recommandations', value: recoCount },
          { name: 'QCM', value: qcmCount },
          { name: 'Entretiens', value: aptCount }
        ];

        const toSortTime = (isoDate?: string): number => {
          if (!isoDate) return 0;
          const ms = Date.parse(isoDate);
          return Number.isNaN(ms) ? 0 : ms;
        };

        const rawActivity: Array<{ id: number; action: string; time: string; type: string; sortTime: number }> = [];
        if (typeof profile.qcm_score === 'number') {
          rawActivity.push({
            id: 90,
            action: `QCM d'orientation complété (${Math.round(profile.qcm_score)}%)`,
            time: profile.qcm_date ? new Date(profile.qcm_date).toLocaleDateString('fr-FR') : 'Récent',
            type: 'qcm',
            sortTime: toSortTime(profile.qcm_date)
          });
        }
        appointments.slice(0, 2).forEach((a: any, idx: number) => {
          rawActivity.push({
            id: 100 + idx,
            action: `Entretien ${a.statut || 'planifié'} (${a.salleOuLien || 'En ligne'})`,
            time: a.dateHeure ? new Date(a.dateHeure).toLocaleDateString('fr-FR') : 'Planifié',
            type: 'rdv',
            sortTime: toSortTime(a.dateHeure)
          });
        });
        conversations.slice(0, 2).forEach((c: any, idx: number) => {
          rawActivity.push({
            id: 200 + idx,
            action: c.titre || 'Échange avec SmartCampus AI',
            time: c.created_at ? new Date(c.created_at).toLocaleDateString('fr-FR') : 'Récent',
            type: 'chat',
            sortTime: toSortTime(c.created_at)
          });
        });

        const recentActivity = rawActivity
          .sort((a, b) => b.sortTime - a.sortTime)
          .slice(0, 6)
          .map(({ sortTime, ...item }, idx) => ({
            ...item,
            id: idx + 1
          }));

        const favoriteMessages = recommendations.slice(0, 4).map((r: any, idx: number) => ({
          id: r.id || idx + 1,
          text: r.justification || `Recommandation : ${r.formation_nom || 'Filière adaptée'}`,
          source: r.formation_nom || 'Orientation IA',
          time: r.score ? `${Math.round(r.score * 100)}% compatibilité` : 'Recommandé'
        }));

        const days = ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'];
        const weeklyMessages = Array(7).fill(0);
        const weeklyActivity = Array(7).fill(0);

        const months = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc'];
        const monthlyMessages = Array(12).fill(0);
        const monthlyActivity = Array(12).fill(0);

        const addDatePoint = (isoDate: string | undefined, isMessage: boolean) => {
          if (!isoDate) return;
          const d = new Date(isoDate);
          if (Number.isNaN(d.getTime())) return;
          const jsDay = d.getDay(); // 0=Dim..6=Sam
          const dayIdx = jsDay === 0 ? 6 : jsDay - 1; // 0=Lun..6=Dim
          const monthIdx = d.getMonth();

          weeklyActivity[dayIdx] += 1;
          monthlyActivity[monthIdx] += 1;
          if (isMessage) {
            weeklyMessages[dayIdx] += 1;
            monthlyMessages[monthIdx] += 1;
          }
        };

        conversations.forEach((c: any) => addDatePoint(c.created_at, true));
        recommendations.forEach((r: any) => addDatePoint(r.created_at || r.dateGeneration, false));
        appointments.forEach((a: any) => addDatePoint(a.dateHeure, false));
        notifications.forEach((n: any) => addDatePoint(n.dateEnvoi, false));
        if (profile.qcm_date) addDatePoint(profile.qcm_date, false);

        const weeklyData = days.map((name, i) => ({
          name,
          messages: weeklyMessages[i],
          activite: weeklyActivity[i]
        }));

        const monthlyData = months.map((name, i) => ({
          name,
          messages: monthlyMessages[i],
          activite: monthlyActivity[i]
        }));

        return {
          profile,
          appointments,
          recommendations,
          notifications,
          progressionData,
          recentActivity,
          favoriteMessages,
          weeklyData,
          monthlyData
        };
      }),
      catchError(() => of(null))
    );
  }

  getAdminDashboard(): Observable<any> {
    if (!this.hasBackendToken()) return of(null);
    const headers = this.getAuthHeaders();
    return forkJoin({
      overview: this.http.get<any>(`${this.apiV1}/stats/overview`, { headers }).pipe(catchError(() => of(null))),
      funnel: this.http.get<any>(`${this.apiV1}/stats/funnel`, { headers }).pipe(catchError(() => of(null))),
      programs: this.http.get<any>(`${this.apiV1}/stats/programs`, { headers }).pipe(catchError(() => of(null))),
      logs: this.http.get<any[]>(`${this.apiV1}/admin/logs`, { headers }).pipe(catchError(() => of([])))
    }).pipe(
      map(res => (res.overview ? res : null)),
      catchError(() => of(null))
    );
  }

  getEnseignantDashboard(): Observable<any> {
    if (!this.hasBackendToken()) return of(null);
    const headers = this.getAuthHeaders();
    return forkJoin({
      candidates: this.http.get<any[]>(`${this.apiV1}/candidates`, { headers }).pipe(catchError(() => of([]))),
      appointments: this.http.get<any[]>(`${this.apiV1}/appointments`, { headers }).pipe(catchError(() => of([])))
    }).pipe(
      catchError(() => of(null))
    );
  }
}
