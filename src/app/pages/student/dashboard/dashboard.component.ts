import { Component, signal, inject, AfterViewInit, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterModule } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../../app/services/auth.service';
import { DashboardService } from '../../../../app/services/dashboard.service';
import { OrientationService, Entretien, CandidatOrientation, NotificationCandidat } from '../../../../app/services/orientation.service';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

@Component({
  selector: 'app-student-dashboard',
  standalone: true,
  imports: [CommonModule, RouterModule, LucideAngularModule],
  templateUrl: './dashboard.component.html'
})
export class DashboardComponent implements OnInit, AfterViewInit, OnDestroy {
  private authService = inject(AuthService);
  private dashboardService = inject(DashboardService);
  private orientationService = inject(OrientationService);
  private router = inject(Router);

  user = this.authService.user;
  candidats = this.orientationService.candidats;
  entretiens = this.orientationService.entretiens;
  notifications = this.orientationService.notifications;
  dernierQCM = this.orientationService.dernierResultatQCM;

  // Récupère les données du candidat connecté
  monCandidat = (): CandidatOrientation | null => {
    const u = this.user();
    if (!u) return null;
    return this.candidats().find(c => c.email.toLowerCase() === u.email.toLowerCase()) || this.candidats()[0] || null;
  };

  // Récupère le prochain entretien du candidat
  monRendezVous = (): Entretien | null => {
    const cand = this.monCandidat();
    if (!cand) return this.entretiens()[0] || null;
    return this.entretiens().find(e => e.candidatEmail.toLowerCase() === cand.email.toLowerCase()) || this.entretiens()[0] || null;
  };

  handleNotifClick(notif: NotificationCandidat) {
    const titreLower = notif.titre.toLowerCase();
    const msgLower = notif.message.toLowerCase();

    if (notif.type === 'rdv' || titreLower.includes('entretien') || msgLower.includes('entretien') || msgLower.includes('rendez-vous')) {
      this.orientationService.ouvrirModalEntretien();
    } else if (notif.type === 'qcm' || titreLower.includes('qcm')) {
      this.router.navigate(['/student/qcm']);
    }
  }
  chartTab = signal<'semaine' | 'mois'>('semaine');
  private chart: Chart | null = null;
  
  weeklyData = ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'].map(day => ({ day, messages: 0, activite: 0 }));

  monthlyData = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc'].map(day => ({
    day,
    messages: 0,
    activite: 0
  }));

  activityData = this.weeklyData;

  recentActivity: Array<{ id: number; action: string; time: string; type: string }> = [];

  favoriteMessages: Array<{ id: number; text: string; source: string; time: string }> = [];

  progressionData = [
    { name: 'Conversations IA', value: 0 },
    { name: 'Recommandations', value: 0 },
    { name: 'QCM', value: 0 },
    { name: 'Entretiens', value: 0 }
  ];

  progressionTab = signal<'bar' | 'pie'>('pie');
  private progChart: Chart | null = null;
  private PROGRESSION_COLORS = ['#1d4b99', '#5a8dee', '#8db2edff', '#bdd9f4ff'];

  ngOnInit() {
    this.orientationService.loadStudentData();
    this.dashboardService.getStudentDashboard().subscribe(data => {
      if (data) {
        if (data.weeklyData) {
          this.weeklyData = data.weeklyData.map((w: any) => ({ day: w.name, messages: w.messages, activite: w.activite }));
          if (this.chartTab() === 'semaine') {
            this.activityData = this.weeklyData;
          }
        }
        if (data.monthlyData) {
          this.monthlyData = data.monthlyData.map((m: any) => ({ day: m.name, messages: m.messages, activite: m.activite }));
          if (this.chartTab() === 'mois') {
            this.activityData = this.monthlyData;
          }
        }
        if (data.progressionData) {
          this.progressionData = data.progressionData;
        }
        if (data.recentActivity) {
          this.recentActivity = data.recentActivity;
        }
        if (data.favoriteMessages) {
          this.favoriteMessages = data.favoriteMessages;
        }
        this.renderChart();
        this.renderProgressionChart();
      }
    });
  }

  ngAfterViewInit() {
    this.renderChart();
    this.renderProgressionChart();
  }

  ngOnDestroy() {
    if (this.chart) {
      this.chart.destroy();
    }
    if (this.progChart) {
      this.progChart.destroy();
    }
  }

  activeData() {
    return this.chartTab() === 'semaine' ? this.weeklyData : this.monthlyData;
  }

  renderChart() {
    const canvas = document.getElementById('activityChart') as HTMLCanvasElement;
    if (!canvas) return;

    if (this.chart) {
      this.chart.destroy();
    }

    const data = this.activeData();

    this.chart = new Chart(canvas, {
      type: 'line',
      data: {
        labels: data.map(d => d.day),
        datasets: [{
          label: 'Activité',
          data: data.map(d => d.activite),
          borderColor: '#1d4b99',
          backgroundColor: 'rgba(29, 75, 153, 0.1)',
          borderWidth: 3,
          fill: true,
          tension: 0.4,
          pointBackgroundColor: '#1d4b99',
          pointBorderColor: '#ffffff',
          pointBorderWidth: 2,
          pointRadius: 5,
          pointHoverRadius: 7
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: '#ffffff',
            titleColor: '#64748b',
            bodyColor: '#1e293b',
            borderColor: '#e2e8f0',
            borderWidth: 1,
            padding: 12,
            cornerRadius: 12,
            callbacks: {
              label: (ctx: any) => ` ${ctx.parsed.y} action(s)`
            }
          }
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { color: '#94a3b8', font: { size: 12 } }
          },
          y: {
            beginAtZero: true,
            grid: { color: '#f1f5f9' },
            ticks: {
              color: '#94a3b8',
              font: { size: 12 },
              maxTicksLimit: 6,
              callback: (v: any) => Number.isInteger(v) ? v : ''
            }
          }
        }
      }
    });
  }

  setChartTab(tab: 'semaine' | 'mois') {
    this.chartTab.set(tab);
    setTimeout(() => this.renderChart(), 0);
  }

  setProgressionTab(tab: 'bar' | 'pie') {
    this.progressionTab.set(tab);
    setTimeout(() => this.renderProgressionChart(), 0);
  }

  renderProgressionChart() {
    const canvas = document.getElementById('progressionChart') as HTMLCanvasElement;
    if (!canvas) return;

    if (this.progChart) {
      this.progChart.destroy();
    }

    const type = this.progressionTab() === 'bar' ? 'bar' : 'pie';
    
    this.progChart = new Chart(canvas, {
      type: type,
      data: {
        labels: this.progressionData.map(d => d.name),
        datasets: [{
          data: this.progressionData.map(d => d.value),
          backgroundColor: this.PROGRESSION_COLORS,
          borderRadius: type === 'bar' ? 8 : 0,
          borderWidth: type === 'pie' ? 2 : 0,
          borderColor: '#ffffff'
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { 
            display: type === 'pie',
            position: 'bottom',
            labels: {
              usePointStyle: true,
              padding: 20,
              font: { size: 12 }
            }
          },
          tooltip: {
            backgroundColor: '#ffffff',
            titleColor: '#64748b',
            bodyColor: '#1e293b',
            borderColor: '#e2e8f0',
            borderWidth: 1,
            padding: 12,
            cornerRadius: 12
          }
        },
        scales: type === 'bar' ? {
          x: {
            grid: { display: false },
            ticks: { font: { size: 12 } }
          },
          y: {
            beginAtZero: true,
            grid: { color: '#f1f5f9' },
            ticks: {
              display: true,
              color: '#94a3b8',
              font: { size: 12 },
              precision: 0
            }
          }
        } : {
          x: { display: false },
          y: { display: false }
        }
      }
    });
  }

  firstName() {
    const name = this.user()?.name;
    return name ? name.split(' ')[0] : 'Étudiant';
  }

  navigateToChat() {
    this.router.navigate(['/student/chatbot']);
  }

  ouvrirMonRendezVous() {
    const rdv = this.monRendezVous();
    if (rdv) {
      this.orientationService.ouvrirModalEntretien(rdv);
    }
  }

  getActivityIcon(type: string): string {
    switch (type) {
      case 'chat': return 'message-square';
      case 'qcm': return 'sparkles';
      case 'doc': return 'book-open';
      case 'profile': return 'user';
      case 'rdv': return 'calendar';
      default: return 'help-circle';
    }
  }

  getActivityColor(type: string): string {
    switch (type) {
      case 'chat': return 'text-[#1d4b99]';
      case 'qcm': return 'text-amber-500';
      case 'doc': return 'text-emerald-500';
      case 'profile': return 'text-slate-400';
      case 'rdv': return 'text-purple-500';
      default: return 'text-slate-400';
    }
  }
}
