import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { OrientationService, QuestionQCM, ResultatQCM } from '../../../services/orientation.service';
import { AuthService } from '../../../services/auth.service';

@Component({
  selector: 'app-qcm',
  standalone: true,
  imports: [CommonModule, RouterModule, LucideAngularModule],
  templateUrl: './qcm.component.html'
})
export class QcmComponent implements OnInit {
  private orientationService = inject(OrientationService);
  private authService = inject(AuthService);

  user = this.authService.user;
  selectedUniversite = signal<'IIT' | 'ISB'>(this.detectUniversite());
  backendQcmId = signal<number | null>(null);
  backendQuestions = signal<QuestionQCM[] | null>(null);
  isLoadingQcm = signal<boolean>(false);
  isSubmitting = signal<boolean>(false);
  qcmError = signal<string | null>(null);

  get questions(): QuestionQCM[] {
    return this.backendQuestions() || [];
  }

  ngOnInit(): void {
    this.orientationService.loadFormations();
    this.orientationService.loadStudentData();
    this.loadBackendQcm();
  }

  loadBackendQcm(): void {
    this.isLoadingQcm.set(true);
    this.qcmError.set(null);
    const cand = this.orientationService.candidats()[0];
    this.orientationService.startOrLoadBackendQcm(this.selectedUniversite(), cand?.filiereSouhaitee).subscribe({
      next: res => {
        this.isLoadingQcm.set(false);
        this.backendQcmId.set(res.qcmId);
        this.backendQuestions.set(res.questions);

        if (res.score !== null && res.score !== undefined && res.datePassation) {
          const score = Math.round(res.score);
          const niveau = (res.niveau || (score >= 70 ? 'Avancé' : score >= 40 ? 'Intermédiaire' : 'Débutant')) as ResultatQCM['niveau'];
          const savedRes: ResultatQCM = {
            candidatId: this.user()?.id || '',
            candidatNom: this.user()?.name || 'Candidat',
            date: new Date(res.datePassation).toLocaleDateString('fr-FR'),
            scoreGlobal: score,
            scoreParDomaine: res.scoreParDomaine || {},
            recommandationIA: res.recommandationIA || cand?.recommandationIA || `Évaluation enregistrée sur SmartCampus (score ${score}%).`,
            filiereSuggeree: res.filiereSuggeree || cand?.recoFiliere || cand?.filiereSouhaitee || '',
            universiteSuggeree: res.universiteSuggeree || this.selectedUniversite(),
            niveau
          };
          this.orientationService.dernierResultatQCM.set(savedRes);
          this.resultat.set(savedRes);
          this.isCompleted.set(true);
        }
      },
      error: err => {
        this.isLoadingQcm.set(false);
        const detail = err?.error?.error?.message || err?.error?.detail || err?.message;
        this.qcmError.set(detail || 'Impossible de charger votre QCM depuis le serveur.');
      }
    });
  }

  private detectUniversite(): 'IIT' | 'ISB' {
    const email = this.user()?.email?.toLowerCase() || '';
    const name = this.user()?.name?.toLowerCase() || '';
    const userUni = this.user()?.university;
    const cand = this.orientationService.candidats().find(
      c => c.email.toLowerCase() === email || c.nom.toLowerCase() === name
    );
    if (cand?.universiteSouhaitee) return cand.universiteSouhaitee;
    if (userUni === 'ISB' || userUni === 'IIT') return userUni;
    return email.includes('isb') ? 'ISB' : 'IIT';
  }

  // État du quiz
  currentIndex = signal<number>(0);
  reponses = signal<Record<number, number>>({});
  isCompleted = signal<boolean>(false);
  resultat = signal<ResultatQCM | null>(null);

  currentQuestion() {
    return this.questions[this.currentIndex()];
  }

  progression() {
    return Math.round(((this.currentIndex() + 1) / this.questions.length) * 100);
  }

  selectionnerReponse(optionIndex: number) {
    const qId = this.currentQuestion().id;
    this.qcmError.set(null);
    this.reponses.update(prev => ({
      ...prev,
      [qId]: optionIndex
    }));
  }

  estOptionChoisie(optionIndex: number): boolean {
    const qId = this.currentQuestion().id;
    return this.reponses()[qId] === optionIndex;
  }

  questionSuivante() {
    const q = this.currentQuestion();
    if (!q || this.reponses()[q.id] === undefined) {
      this.qcmError.set('Veuillez sélectionner une réponse avant de continuer.');
      return;
    }
    this.qcmError.set(null);
    if (this.currentIndex() < this.questions.length - 1) {
      this.currentIndex.update(i => i + 1);
    } else {
      this.validerQCM();
    }
  }

  questionPrecedente() {
    this.qcmError.set(null);
    if (this.currentIndex() > 0) {
      this.currentIndex.update(i => i - 1);
    }
  }

  validerQCM() {
    const nom = this.user()?.name || 'Candidat';
    const qcmId = this.backendQcmId();
    if (!qcmId) {
      this.qcmError.set('Session QCM introuvable côté serveur. Veuillez recharger le test.');
      return;
    }
    this.isSubmitting.set(true);
    this.qcmError.set(null);
    this.orientationService
      .submitBackendQcmAnswers(qcmId, this.reponses(), this.questions, nom, this.selectedUniversite())
      .subscribe({
        next: backendRes => {
          this.isSubmitting.set(false);
          this.resultat.set(backendRes);
          this.isCompleted.set(true);
          this.orientationService.loadStudentData();
        },
        error: err => {
          this.isSubmitting.set(false);
          const detail = err?.error?.error?.message || err?.error?.detail || err?.message;
          this.qcmError.set(detail || "Erreur lors de l'enregistrement du QCM sur le serveur. Veuillez réessayer.");
        }
      });
  }

  recommencer() {
    this.reponses.set({});
    this.currentIndex.set(0);
    this.isCompleted.set(false);
    this.resultat.set(null);
  }
}

