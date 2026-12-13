import { Component, signal, inject, ElementRef, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule, FormBuilder, FormGroup } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../../services/auth.service';
import { OrientationService, Entretien } from '../../../services/orientation.service';
import { animate, style, transition, trigger } from '@angular/animations';

@Component({
  selector: 'app-profile',
  standalone: true,
  imports: [CommonModule, FormsModule, ReactiveFormsModule, LucideAngularModule],
  templateUrl: './profile.component.html',
  styleUrls: ['./profile.component.css'],
  animations: [
    trigger('fadeInOut', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(-20px)' }),
        animate('300ms ease-out', style({ opacity: 1, transform: 'translateY(0)' }))
      ]),
      transition(':leave', [
        animate('300ms ease-in', style({ opacity: 0, transform: 'translateY(-20px)' }))
      ])
    ])
  ]
})
export class ProfileComponent {
  private authService = inject(AuthService);
  private orientationService = inject(OrientationService);
  private fb = inject(FormBuilder);

  user = this.authService.user;
  entretiens = this.orientationService.entretiens;

  monRendezVous = (): Entretien | null => {
    const email = this.user()?.email?.toLowerCase() || '';
    const list = this.entretiens();
    return list.find(e => e.candidatEmail.toLowerCase() === email) || list[0] || null;
  };

  activeTab = signal<string>('informations');
  isEditing = signal<boolean>(false);
  showToast = signal<boolean>(false);
  avatarImage = signal<string | null>(null);
  showPassword = signal<boolean>(false);

  profileData = signal({
    nom: '',
    prenom: '',
    email: '',
    motDePasse: '********',
    phone: '',
    birthDate: '',
    cin: '',
    passport: '',
    country: 'Tunisie',
    sex: '',
    address: '',
    lastDiploma: '',
    diplomaYear: '',
    university: 'IIT',
    desiredDiploma: '',
    level: '',
    courseTime: '',
    knownBy: '',
    status: 'Actif',
    inscriptionDate: ''
  });

  studentId = '—';

  editForm: FormGroup;

  tabs = [
    { id: 'informations', label: 'Informations' },
    { id: 'activite', label: 'Activité récente' },
    { id: 'rendez-vous', label: 'Rendez-vous' }
  ];

  get activities() {
    const items: Array<{ title: string; description: string; time: string; icon: string; bg: string; color: string }> = [];

    for (const ent of this.orientationService.entretiens().slice(0, 3)) {
      items.push({
        title: `Entretien ${ent.statut.toLowerCase()}`,
        description: `${ent.salleOuLien || 'En ligne'}${ent.avisEnseignant ? ' — Avis : ' + ent.avisEnseignant : ''}`,
        time: ent.date ? `${ent.date} à ${ent.heure}` : 'Récent',
        icon: ent.statut === 'Terminé' || ent.statut === 'Confirmé' ? 'check-circle' : 'calendar',
        bg: ent.statut === 'Reporté' ? 'bg-amber-50' : 'bg-blue-50',
        color: ent.statut === 'Reporté' ? 'text-amber-600' : 'text-[#1d4b99]'
      });
    }

    for (const n of this.orientationService.notifications().slice(0, 4)) {
      if (items.length >= 6) break;
      items.push({
        title: n.titre,
        description: n.message,
        time: n.date || 'Récent',
        icon: n.type === 'qcm' ? 'clipboard-check' : (n.type === 'rdv' ? 'calendar' : 'bell'),
        bg: n.type === 'qcm' ? 'bg-purple-50' : 'bg-emerald-50',
        color: n.type === 'qcm' ? 'text-purple-600' : 'text-emerald-600'
      });
    }

    return items;
  }



  constructor() {
    const u = this.user();
    if (u) {
      const parts = (u.name || '').trim().split(/\s+/);
      const prenom = parts[0] || '';
      const nom = parts.slice(1).join(' ') || '';
      this.studentId = u.id || '—';
      this.profileData.update(d => ({
        ...d,
        nom,
        prenom,
        email: u.email || '',
        university: u.university || d.university,
        desiredDiploma: u.field || d.desiredDiploma
      }));
    }

    this.editForm = this.fb.group({
      nom: [this.profileData().nom],
      prenom: [this.profileData().prenom],
      email: [this.profileData().email],
      motDePasse: [this.profileData().motDePasse],
      phone: [this.profileData().phone],
      birthDate: [this.profileData().birthDate],
      cin: [this.profileData().cin],
      passport: [this.profileData().passport],
      country: [this.profileData().country],
      sex: [this.profileData().sex],
      address: [this.profileData().address],
      lastDiploma: [this.profileData().lastDiploma],
      diplomaYear: [this.profileData().diplomaYear],
      university: [this.profileData().university],
      desiredDiploma: [this.profileData().desiredDiploma],
      level: [this.profileData().level],
      courseTime: [this.profileData().courseTime],
      knownBy: [this.profileData().knownBy]
    });

    this.orientationService.loadStudentData();
    this.orientationService.getMyCandidateProfile().subscribe(me => {
      if (me) {
        if (me.id) {
          this.studentId = String(me.id);
        }
        const updated = {
          ...this.profileData(),
          nom: me.nom || this.profileData().nom,
          prenom: me.prenom || this.profileData().prenom,
          email: me.email || this.profileData().email,
          phone: me.telephone || '',
          birthDate: me.dateNaissance || '',
          cin: me.CIN || '',
          passport: me.passport || '',
          country: me.pays || 'Tunisie',
          sex: me.sexe || '',
          address: me.adresse || '',
          lastDiploma: me.dernierDiplomeObtenu || '',
          diplomaYear: me.anneeObtention || '',
          university: me.universite || this.profileData().university,
          desiredDiploma: me.diplomeSouhaite || '',
          level: me.niveau ? String(me.niveau) : '',
          courseTime: me.cours || '',
          knownBy: me.sourceConnaissanceUniversite || '',
          inscriptionDate: me.created_at ? me.created_at.split('T')[0] : ''
        };
        this.profileData.set(updated);
        this.editForm.patchValue(updated);
      }
    });
  }

  initials() {
    const p = this.profileData().prenom?.trim()?.[0] || '';
    const n = this.profileData().nom?.trim()?.[0] || '';
    return (p + n).toUpperCase().slice(0, 2) || 'C';
  }

  formatDate(dateStr: string) {
    if (!dateStr) return '';
    return new Date(dateStr).toLocaleDateString('fr-FR');
  }

  setActiveTab(tabId: string) {
    this.activeTab.set(tabId);
  }

  startEdit() {
    this.editForm.patchValue(this.profileData());
    this.isEditing.set(true);
  }

  cancelEdit() {
    this.isEditing.set(false);
  }

  handleSave() {
    if (this.editForm.valid) {
      const v = this.editForm.value;
      this.profileData.set(v);
      this.orientationService.updateMyCandidateProfile({
        nom: v.nom,
        prenom: v.prenom,
        telephone: v.phone || null,
        CIN: v.cin || null,
        passport: v.passport || null,
        pays: v.country || null,
        dateNaissance: v.birthDate || null,
        sexe: v.sex || null,
        adresse: v.address || null,
        universite: v.university || null,
        dernierDiplomeObtenu: v.lastDiploma || null,
        anneeObtention: v.diplomaYear || null,
        diplomeSouhaite: v.desiredDiploma || null,
        niveau: v.level ? Number(v.level) : null,
        cours: v.courseTime || null,
        sourceConnaissanceUniversite: v.knownBy || null
      }).subscribe(updated => {
        if (updated) {
          this.authService.user.update(curr => curr ? {
            ...curr,
            name: `${v.prenom || ''} ${v.nom || ''}`.trim() || curr.name,
            university: v.university || curr.university,
            field: v.desiredDiploma || curr.field
          } : curr);
          this.orientationService.loadStudentData();
        }
      });
      this.isEditing.set(false);
      this.showToast.set(true);
      setTimeout(() => this.showToast.set(false), 3000);
    }
  }

  handleImageUpload(event: any) {
    const file = event.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = () => {
        this.avatarImage.set(reader.result as string);
        this.authService.updateAvatar(reader.result as string);
      };
      reader.readAsDataURL(file);
    }
  }
}
