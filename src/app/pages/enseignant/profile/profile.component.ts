import { Component, signal, computed, inject, ViewChild, ElementRef, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../services/auth.service';
import { OrientationService } from '../../../services/orientation.service';
import { animate, style, transition, trigger } from '@angular/animations';

interface Activity {
  id: number;
  action: string;
  description: string;
  time: string;
  icon: string;
  color: string;
  bg: string;
}

@Component({
  selector: 'app-enseignant-profile',
  standalone: true,
  imports: [CommonModule, FormsModule, LucideAngularModule],
  templateUrl: './profile.component.html',
  animations: [
    trigger('toastAnimation', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(-20px)' }),
        animate('300ms ease-out', style({ opacity: 1, transform: 'translateY(0)' }))
      ]),
      transition(':leave', [
        animate('300ms ease-in', style({ opacity: 0, transform: 'translateY(-20px)' }))
      ])
    ]),
    trigger('tabTransition', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(10px)' }),
        animate('300ms ease-out', style({ opacity: 1, transform: 'translateY(0)' }))
      ])
    ])
  ]
})
export class EnseignantProfileComponent implements OnInit {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);

  @ViewChild('avatarInput') avatarInput!: ElementRef<HTMLInputElement>;

  isEditing = signal(false);
  isSaving = signal(false);
  activeTab = signal('informations');
  showToast = signal(false);

  private currentUser = this.authService.user();
  private nameParts = (this.currentUser?.name || '').trim().split(/\s+/).filter(Boolean);
  private initialPrenom = this.nameParts[0] || '';
  private initialNom = this.nameParts.slice(1).join(' ') || '';

  avatarImage = signal<string | null>(this.currentUser?.avatar || null);

  formData = signal({
    nom: this.initialNom,
    prenom: this.initialPrenom,
    email: this.currentUser?.email || '',
    motDePasse: '********',
    phone: '',
    role: 'Enseignant',
    university: this.currentUser?.university === 'ISB' ? 'ISB' : 'IIT',
    department: this.currentUser?.field || '',
    grade: ''
  });

  // Working data for form
  editData = { ...this.formData() };

  initials = computed(() => {
    const p = this.formData().prenom?.[0] || 'E';
    const n = this.formData().nom?.[0] || 'N';
    return (p + n).toUpperCase();
  });

  tabs = [
    { id: 'informations', label: 'Informations' },
    { id: 'activite', label: 'Activité récente' }
  ];

  async ngOnInit(): Promise<void> {
    this.orientationService.loadTeacherData();
    this.orientationService.loadMyNotifications();
    const me = await this.authService.getMyProfile();
    if (me) {
      this.formData.set({
        nom: me.nom || '',
        prenom: me.prenom || '',
        email: me.email || '',
        motDePasse: '********',
        phone: me.telephone || '',
        role: 'Enseignant',
        university: me.universite === 'ISB' ? 'ISB' : 'IIT',
        department: me.departement || me.specialite || '',
        grade: me.gradAcademique || ''
      });
      this.editData = { ...this.formData() };
    }
  }

  get recentActivities(): Activity[] {
    const uni = this.formData().university;
    const uniCandidats = this.orientationService.candidats().filter(c => c.universiteSouhaitee === uni);
    const entretiens = [...this.orientationService.entretiens()].sort(
      (a, b) => (Number(b.id) || 0) - (Number(a.id) || 0)
    );
    const notifs = this.orientationService.notifications();

    const items: Activity[] = [];
    let nextId = 1;

    for (const ent of entretiens.slice(0, 4)) {
      if (ent.statut === 'Terminé') {
        items.push({
          id: nextId++,
          action: `Entretien clôturé — ${ent.candidatNom}`,
          description: ent.avisEnseignant ? `Avis : ${ent.avisEnseignant}` : 'Compte-rendu enregistré',
          time: ent.date ? `${ent.date} ${ent.heure}` : 'Récemment',
          icon: 'check-circle',
          color: 'text-emerald-600',
          bg: 'bg-emerald-50'
        });
      } else if (ent.statut === 'Confirmé') {
        items.push({
          id: nextId++,
          action: `Entretien confirmé — ${ent.candidatNom}`,
          description: ent.salleOuLien || 'En ligne',
          time: ent.date ? `${ent.date} ${ent.heure}` : 'À venir',
          icon: 'check-circle',
          color: 'text-teal-600',
          bg: 'bg-teal-50'
        });
      } else if (ent.statut === 'Reporté') {
        items.push({
          id: nextId++,
          action: `Demande de report — ${ent.candidatNom}`,
          description: ent.salleOuLien || 'En ligne',
          time: ent.date ? `${ent.date} ${ent.heure}` : 'Récemment',
          icon: 'calendar',
          color: 'text-amber-600',
          bg: 'bg-amber-50'
        });
      } else {
        items.push({
          id: nextId++,
          action: `Entretien planifié — ${ent.candidatNom}`,
          description: ent.salleOuLien || 'En ligne',
          time: ent.date ? `${ent.date} ${ent.heure}` : 'À venir',
          icon: 'calendar',
          color: 'text-[#1d4b99]',
          bg: 'bg-blue-50'
        });
      }
    }

    for (const n of notifs.slice(0, 3)) {
      if (items.length >= 6) break;
      items.push({
        id: nextId++,
        action: n.titre,
        description: n.message,
        time: n.date || 'Récemment',
        icon: 'bell',
        color: 'text-purple-600',
        bg: 'bg-purple-50'
      });
    }

    for (const cand of uniCandidats.filter(c => c.statutOrientation.includes('validée') || c.statutOrientation.includes('ajustée')).slice(0, 2)) {
      if (items.length >= 6) break;
      items.push({
        id: nextId++,
        action: `${cand.statutOrientation} — ${cand.nom}`,
        description: cand.filiereSouhaitee,
        time: cand.dateInscription || 'Récemment',
        icon: 'user-check',
        color: 'text-[#1d4b99]',
        bg: 'bg-blue-50'
      });
    }

    return items;
  }

  startEditing() {
    this.editData = { ...this.formData() };
    this.isEditing.set(true);
  }

  onAvatarChange(event: any) {
    const file = event.target.files[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (e: any) => {
        this.avatarImage.set(e.target.result);
        this.authService.updateAvatar(e.target.result);
      };
      reader.readAsDataURL(file);
    }
  }

  async handleSave(): Promise<void> {
    this.isSaving.set(true);
    try {
      const updated = await this.authService.updateMyProfile({
        nom: this.editData.nom.trim(),
        prenom: this.editData.prenom.trim(),
        telephone: this.editData.phone.trim(),
        departement: this.editData.department.trim(),
        gradAcademique: this.editData.grade.trim(),
        universite: this.editData.university
      });
      if (updated) {
        this.formData.set({
          ...this.editData,
          nom: updated.nom,
          prenom: updated.prenom,
          phone: updated.telephone || '',
          department: updated.departement || updated.specialite || '',
          grade: updated.gradAcademique || '',
          university: updated.universite === 'ISB' ? 'ISB' : 'IIT'
        });
      } else {
        this.formData.set({ ...this.editData });
      }
      this.authService.user.update(u => u ? {
        ...u,
        name: `${this.formData().prenom} ${this.formData().nom}`.trim(),
        field: this.formData().department,
        university: this.formData().university === 'ISB' ? 'ISB' : 'IIT'
      } : u);
      this.isEditing.set(false);
      this.showToast.set(true);
      setTimeout(() => this.showToast.set(false), 3000);
    } finally {
      this.isSaving.set(false);
    }
  }
}
