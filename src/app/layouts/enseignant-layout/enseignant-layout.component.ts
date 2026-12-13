import { Component, signal, inject, computed, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterModule, RouterLinkActive, RouterLink } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../services/auth.service';
import { OrientationService, NotificationCandidat } from '../../services/orientation.service';

@Component({
  selector: 'app-enseignant-layout',
  standalone: true,
  imports: [CommonModule, RouterModule, RouterLinkActive, RouterLink, LucideAngularModule],
  templateUrl: './enseignant-layout.component.html',
  styles: [`
    .active-link {
      color: #1d4b99 !important;
    }
  `]
})
export class EnseignantLayoutComponent implements OnInit {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);
  private router = inject(Router);

  user = this.authService.user;
  teacherUni = computed<'IIT' | 'ISB'>(() => this.user()?.university === 'ISB' ? 'ISB' : 'IIT');
  isMobileMenuOpen = signal<boolean>(false);
  isProfileOpen = signal<boolean>(false);
  isNotifsOpen = signal<boolean>(false);

  notifications = this.orientationService.notifications;
  unreadCount = () => this.notifications().filter(n => !n.lue).length;

  navItems = [
    { path: '/enseignant/dashboard', label: 'Tableau de bord' },
    { path: '/enseignant/results', label: 'Résultats QCM' },
    { path: '/enseignant/entretiens', label: 'Entretiens' },
    { path: '/enseignant/students', label: 'Candidats orientés' },

  ];

  constructor() { }

  initials() {
    const u = this.user();
    if (!u || !u.name) return 'E';
    return u.name.split(' ').map((n: string) => n[0]).join('').toUpperCase().slice(0, 2);
  }

  toggleMobileMenu() {
    this.isMobileMenuOpen.update(v => !v);
  }

  ngOnInit(): void {
    this.orientationService.loadMyNotifications();
  }

  toggleNotifs() {
    this.isNotifsOpen.update(v => !v);
    this.isProfileOpen.set(false);
    if (this.isNotifsOpen()) {
      this.orientationService.loadMyNotifications();
    }
  }

  handleNotifClick(notif: NotificationCandidat) {
    this.orientationService.marquerNotifLue(notif.id);
    this.isNotifsOpen.set(false);
    this.router.navigate(['/enseignant/entretiens']);
  }

  toggleProfile() {
    this.isProfileOpen.update(v => !v);
    this.isNotifsOpen.set(false);
  }

  navigateTo(path: string) {
    this.router.navigate([path]);
    this.isProfileOpen.set(false);
  }

  handleLogout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
