import { Component, signal, computed, inject, ViewChild, ElementRef, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../services/auth.service';
import { DocumentService, AdminDocument } from '../../../services/document.service';
import { FormationService, FormationItem } from '../../../services/formation.service';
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
  selector: 'app-admin-profile',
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
export class AdminProfileComponent implements OnInit {
  private authService = inject(AuthService);
  private documentService = inject(DocumentService);
  private formationService = inject(FormationService);
  private orientationService = inject(OrientationService);

  @ViewChild('avatarInput') avatarInput!: ElementRef<HTMLInputElement>;

  isEditing = signal(false);
  activeTab = signal('informations');
  showToast = signal(false);
  avatarImage = signal<string | null>(this.authService.user()?.avatar || null);

  private recentDocs = signal<AdminDocument[]>([]);
  private recentFormations = signal<FormationItem[]>([]);

  formData = signal({
    nom: '',
    prenom: '',
    email: this.authService.user()?.email || '',
    motDePasse: '********',
    phone: '',
    role: 'Administrateur',
    department: ''
  });

  // Working data for form
  editData = { ...this.formData() };

  initials = computed(() => {
    const p = this.formData().prenom?.[0] || 'A';
    const n = this.formData().nom?.[0] || 'D';
    return (p + n).toUpperCase().slice(0, 2);
  });

  tabs = [
    { id: 'informations', label: 'Informations' },
    { id: 'activite', label: 'Activité récente' }
  ];

  async ngOnInit(): Promise<void> {
    this.orientationService.loadTeacherData();

    this.documentService.getDocuments().subscribe(docs => {
      if (docs) this.recentDocs.set(docs.slice(0, 3));
    });
    this.formationService.getFormations().subscribe(forms => {
      if (forms) this.recentFormations.set(forms.slice(0, 3));
    });

    const me = await this.authService.getMyProfile();
    if (me) {
      this.formData.set({
        nom: me.nom || '',
        prenom: me.prenom || '',
        email: me.email || '',
        motDePasse: '********',
        phone: me.telephone || '',
        role: 'Administrateur',
        department: me.departement || 'Administration'
      });
      this.editData = { ...this.formData() };
    }
  }

  get recentActivities(): Activity[] {
    const items: Activity[] = [];
    let nextId = 1;

    for (const doc of this.recentDocs().slice(0, 2)) {
      items.push({
        id: nextId++,
        action: `Document ${doc.status.toLowerCase()}`,
        description: `${doc.title} (${doc.formation || doc.category})`,
        time: doc.date || 'Récent',
        icon: 'file-text',
        color: 'text-blue-600',
        bg: 'bg-blue-50'
      });
    }

    for (const f of this.recentFormations().slice(0, 2)) {
      items.push({
        id: nextId++,
        action: `Formation ${f.universite}`,
        description: `${f.nom} (${f.duree} ans)`,
        time: f.statut_publication === 'publie' ? 'Publiée' : f.statut_publication,
        icon: 'graduation-cap',
        color: 'text-[#1d4b99]',
        bg: 'bg-indigo-50'
      });
    }

    for (const ent of this.orientationService.entretiens().slice(0, 2)) {
      items.push({
        id: nextId++,
        action: `Entretien ${ent.statut.toLowerCase()} — ${ent.candidatNom}`,
        description: ent.salleOuLien || 'En ligne',
        time: ent.date ? `${ent.date} ${ent.heure}` : 'Récent',
        icon: ent.statut === 'Terminé' || ent.statut === 'Confirmé' ? 'check-circle' : 'calendar',
        color: ent.statut === 'Reporté' ? 'text-amber-600' : 'text-emerald-600',
        bg: ent.statut === 'Reporté' ? 'bg-amber-50' : 'bg-emerald-50'
      });
    }

    return items;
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
    const updated = await this.authService.updateMyProfile({
      nom: this.editData.nom.trim(),
      prenom: this.editData.prenom.trim(),
      telephone: this.editData.phone.trim(),
      departement: this.editData.department.trim()
    });
    if (updated) {
      this.formData.set({
        ...this.editData,
        nom: updated.nom,
        prenom: updated.prenom,
        phone: updated.telephone || '',
        department: updated.departement || ''
      });
    } else {
      this.formData.set({ ...this.editData });
    }
    this.authService.user.update(u => u ? {
      ...u,
      name: `${this.formData().prenom} ${this.formData().nom}`.trim()
    } : u);
    this.isEditing.set(false);
    this.showToast.set(true);
    setTimeout(() => this.showToast.set(false), 3000);
  }
}
