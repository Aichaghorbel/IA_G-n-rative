import { Component, signal, computed, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule, RouterLinkActive, RouterLink, NavigationEnd } from '@angular/router';
import { filter } from 'rxjs';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../services/auth.service';
import { OrientationService, NotificationCandidat } from '../../services/orientation.service';
import { ChatbotFabComponent } from '../../components/chatbot-fab/chatbot-fab.component';

@Component({
  selector: 'app-student-layout',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, RouterLinkActive, RouterLink, LucideAngularModule, ChatbotFabComponent],
  templateUrl: './student-layout.component.html',
  styles: [`
    .active-link {
      color: #1d4b99 !important;
    }
  `]
})
export class StudentLayoutComponent implements OnInit {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);
  private router = inject(Router);

  user = this.authService.user;
  isMobileMenuOpen = signal<boolean>(false);
  isProfileOpen = signal<boolean>(false);
  isNotifsOpen = signal<boolean>(false);

  selectedEntretienModal = this.orientationService.selectedEntretienModal;
  isRescheduling = signal<boolean>(false);
  isResponding = signal<boolean>(false);
  proposedDate = '';
  rescheduleMotif = '';
  responseFeedback = signal<string | null>(null);

  currentUrl = signal<string>(this.router.url);
  isFullWidth = computed(() => {
    return this.currentUrl().includes('/preinscription');
  });

  notifications = this.orientationService.notifications;
  unreadCount = () => this.notifications().filter(n => !n.lue).length;

  navItems: Array<{ path: string; label: string; icon?: string }> = [
    { path: '/student/dashboard', label: 'Tableau de bord' },
    { path: '/student/parcours', label: 'Parcours' },
  ];

  constructor() {
    this.router.events.pipe(
      filter((e): e is NavigationEnd => e instanceof NavigationEnd)
    ).subscribe((e) => {
      this.currentUrl.set(e.urlAfterRedirects || e.url);
    });
  }

  ngOnInit(): void {
    this.orientationService.loadStudentData();
  }

  initials() {
    const u = this.user();
    if (!u || !u.name) return 'U';
    return u.name.split(' ').map((n: string) => n[0]).join('').toUpperCase().slice(0, 2);
  }

  toggleMobileMenu() {
    this.isMobileMenuOpen.update(v => !v);
  }

  toggleProfile() {
    this.isProfileOpen.update(v => !v);
    this.isNotifsOpen.set(false);
  }

  toggleNotifs() {
    this.isNotifsOpen.update(v => !v);
    this.isProfileOpen.set(false);
    if (this.isNotifsOpen()) {
      this.orientationService.loadStudentData();
      this.orientationService.marquerToutesNotifsLues();
    }
  }

  navigateTo(path: string) {
    this.router.navigate([path]);
    this.isProfileOpen.set(false);
    this.isNotifsOpen.set(false);
  }

  handleNotifClick(notif: NotificationCandidat) {
    this.isNotifsOpen.set(false);
    const titreLower = notif.titre.toLowerCase();
    const msgLower = notif.message.toLowerCase();

    if (notif.type === 'rdv' || titreLower.includes('entretien') || msgLower.includes('entretien') || msgLower.includes('rendez-vous')) {
      this.orientationService.ouvrirModalEntretien();
    } else if (notif.type === 'qcm' || titreLower.includes('qcm')) {
      this.router.navigate(['/student/qcm']);
    } else if (notif.type === 'orientation') {
      this.router.navigate(['/student/dashboard']);
    }
  }

  fermerModalEntretien() {
    this.isRescheduling.set(false);
    this.proposedDate = '';
    this.rescheduleMotif = '';
    this.responseFeedback.set(null);
    this.orientationService.fermerModalEntretien();
  }

  confirmerEntretien() {
    const ent = this.selectedEntretienModal();
    if (!ent) return;
    this.isResponding.set(true);
    this.orientationService.respondToAppointment(ent.id, 'confirm').subscribe(res => {
      this.isResponding.set(false);
      if (res) {
        this.isRescheduling.set(false);
        this.responseFeedback.set('Votre présence à l’entretien a été confirmée. L’enseignant a été notifié.');
      }
    });
  }

  ouvrirReportEntretien() {
    this.isRescheduling.set(true);
    this.responseFeedback.set(null);
  }

  envoyerDemandeReport() {
    const ent = this.selectedEntretienModal();
    if (!ent) return;
    this.isResponding.set(true);
    this.orientationService.respondToAppointment(
      ent.id,
      'reschedule',
      this.proposedDate.trim(),
      this.rescheduleMotif.trim()
    ).subscribe(res => {
      this.isResponding.set(false);
      if (res) {
        this.isRescheduling.set(false);
        this.proposedDate = '';
        this.rescheduleMotif = '';
        this.responseFeedback.set('Votre demande de report a été envoyée à l’enseignant.');
      }
    });
  }

  handleLogout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
