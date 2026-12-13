import { Component, inject, OnInit, computed, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../services/auth.service';
import { OrientationService, CandidatOrientation } from '../../../services/orientation.service';
import { FormationItem, FormationService } from '../../../services/formation.service';
import { AdminDocument, DocumentService } from '../../../services/document.service';

@Component({
  selector: 'app-admin-dashboard',
  standalone: true,
  imports: [CommonModule, RouterModule, LucideAngularModule],
  templateUrl: './admin-dashboard.component.html'
})
export class AdminDashboardComponent implements OnInit {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);
  private formationService = inject(FormationService);
  private documentService = inject(DocumentService);

  user = this.authService.user;
  candidats = this.orientationService.candidats;
  entretiens = this.orientationService.entretiens;
  formations = signal<FormationItem[]>([]);
  documents = signal<AdminDocument[]>([]);

  candidatsAValider = computed(() =>
    this.candidats().filter(c => c.qcmPasse)
  );

  formationsPubliees = computed(() =>
    this.formations().filter(f => f.statut_publication === 'publie')
  );

  documentsPublies = computed(() =>
    this.documents().filter(d => d.status === 'Publié')
  );

  orientationsValideesCount = computed(() =>
    this.candidatsAValider().filter(c =>
      Boolean(c.orientationValidee?.trim()) ||
      c.statutOrientation === 'Orientation validée' ||
      c.statutOrientation === 'Orientation ajustée'
    ).length
  );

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

  getFormationStatusLabel(status: string): string {
    if (status === 'publie') return 'Publiée';
    if (status === 'archive') return 'Archivée';
    return 'Brouillon';
  }

  scoreQcmMoyen = computed(() => {
    const passes = this.candidats().filter(c => c.qcmPasse && typeof c.scoreQcm === 'number');
    if (passes.length === 0) return '0%';
    const total = passes.reduce((acc, c) => acc + (c.scoreQcm || 0), 0);
    return `${Math.round(total / passes.length)}%`;
  });

  stats = computed(() => [
    {
      label: 'Candidats',
      value: this.candidats().length,
      icon: 'users',
      color: 'text-blue-600',
      bg: 'bg-blue-50'
    },
    {
      label: 'Formations publiées',
      value: this.formationsPubliees().length,
      icon: 'graduation-cap',
      color: 'text-amber-600',
      bg: 'bg-amber-50'
    },
    {
      label: 'Documents publiés',
      value: this.documentsPublies().length,
      icon: 'file-text',
      color: 'text-purple-600',
      bg: 'bg-purple-50'
    },
    {
      label: 'Orientations validées',
      value: this.orientationsValideesCount(),
      icon: 'check-circle',
      color: 'text-emerald-600',
      bg: 'bg-emerald-50'
    }
  ]);

  ngOnInit(): void {
    this.orientationService.loadTeacherData();
    this.formationService.getFormations().subscribe(list => {
      if (list) this.formations.set(list);
    });
    this.documentService.getFormations().subscribe(() => {
      this.documentService.getDocuments().subscribe(docs => {
        if (docs) this.documents.set(docs);
      });
    });
  }
}
