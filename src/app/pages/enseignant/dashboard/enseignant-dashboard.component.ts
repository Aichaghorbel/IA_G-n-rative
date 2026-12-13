import { Component, inject, OnInit, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../services/auth.service';
import { OrientationService, CandidatOrientation } from '../../../services/orientation.service';

@Component({
  selector: 'app-enseignant-dashboard',
  standalone: true,
  imports: [CommonModule, RouterModule, LucideAngularModule],
  templateUrl: './enseignant-dashboard.component.html'
})
export class EnseignantDashboardComponent implements OnInit {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);

  user = this.authService.user;
  teacherUni = computed<'IIT' | 'ISB'>(() =>
    this.authService.user()?.university === 'ISB' ? 'ISB' : 'IIT'
  );
  allCandidats = this.orientationService.candidats;
  candidats = computed(() =>
    this.allCandidats().filter(c => c.universiteSouhaitee === this.teacherUni())
  );
  entretiens = computed(() => {
    const uni = this.teacherUni();
    const allowedIds = new Set(this.candidats().map(c => c.id));
    return this.orientationService.entretiens().filter(e => {
      const cand = this.allCandidats().find(c => c.id === e.candidatId);
      if (cand) return cand.universiteSouhaitee === uni;
      return true;
    });
  });

  prochainsEntretiens = () => this.entretiens().filter(e => e.statut === 'Planifié' || e.statut === 'Confirmé');
  candidatsAValider = () => this.candidats().filter(c => c.qcmPasse);

  getAvisEnseignant(candidatId: string): 'Favorable' | 'Défavorable' | null {
    const ent = this.entretiens().find(e => e.candidatId === candidatId && e.avisEnseignant);
    return ent?.avisEnseignant ?? null;
  }

  getScoreColorClass(score?: number): { bar: string; text: string } {
    if (score === undefined || score === null) {
      return { bar: 'bg-slate-200', text: 'text-slate-400' };
    }
    if (score >= 50) return { bar: 'bg-emerald-500', text: 'text-emerald-700' };
    if (score >= 20) return { bar: 'bg-amber-400', text: 'text-amber-700' };
    return { bar: 'bg-red-500', text: 'text-red-600' };
  }

  getRecoFiliere(c: CandidatOrientation): string {
    if (c.recoFiliere) return c.recoFiliere;
    if (c.recommandationIA) return c.recommandationIA;
    if (!c.qcmPasse) return 'Test QCM en attente';
    return c.filiereSouhaitee;
  }

  getOrientationLabel(statut: string): string {
    switch (statut) {
      case 'Orientation validée': return 'Validée';
      case 'Orientation ajustée': return 'Ajustée';
      case 'En attente entretien': return 'À valider';
      case 'En attente QCM': return 'En attente';
      default: return statut;
    }
  }

  scoreQcmMoyen = () => {
    const passes = this.candidats().filter(c => c.qcmPasse && typeof c.scoreQcm === 'number');
    if (passes.length === 0) return '0%';
    const total = passes.reduce((acc, c) => acc + (c.scoreQcm || 0), 0);
    return `${Math.round(total / passes.length)}%`;
  };

  stats = () => [
    { label: 'Candidats', value: this.candidats().length, icon: 'users', color: 'text-blue-600', bg: 'bg-blue-50' },
    { label: 'Entretiens planifiés', value: this.prochainsEntretiens().length, icon: 'calendar', color: 'text-amber-600', bg: 'bg-amber-50' },
    { label: 'Score QCM moyen', value: this.scoreQcmMoyen(), icon: 'clipboard-check', color: 'text-purple-600', bg: 'bg-purple-50' },
    { label: 'Orientations validées', value: this.entretiens().filter(e => Boolean(e.orientationFinale?.trim())).length, icon: 'check-circle', color: 'text-emerald-600', bg: 'bg-emerald-50' }
  ];

  ngOnInit() {
    this.orientationService.loadTeacherData();
  }
}
