import { Component, signal, computed, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { animate, style, transition, trigger } from '@angular/animations';
import { firstValueFrom } from 'rxjs';
import {
  FormationItem,
  FormationPayload,
  FormationService,
  FormationStatus
} from '../../../services/formation.service';

export interface TarifFormItem {
  id?: number;
  montant_9mois: number | null;
  type: string;
  Annee: string;
  devise: string;
}

export interface MatiereFormItem {
  id?: number;
  nom: string;
  description: string;
  coefficient: number;
  volumeHoraire: number;
}

export interface ProgrammeFormItem {
  id?: number;
  nom: string;
  description: string;
  semestre: number;
  matieres: MatiereFormItem[];
}

export interface SpecialiteFormItem {
  id?: number;
  nom: string;
  description: string;
  contact: string;
  tarifs: TarifFormItem[];
  programmes: ProgrammeFormItem[];
}

@Component({
  selector: 'app-formations',
  standalone: true,
  imports: [CommonModule, FormsModule, LucideAngularModule],
  templateUrl: './formations.component.html',
  animations: [
    trigger('fadeIn', [
      transition(':enter', [style({ opacity: 0 }), animate('200ms ease-out', style({ opacity: 1 }))]),
      transition(':leave', [animate('200ms ease-in', style({ opacity: 0 }))])
    ]),
    trigger('modalSlide', [
      transition(':enter', [
        style({ transform: 'scale(0.95) translateY(20px)', opacity: 0 }),
        animate('300ms cubic-bezier(0.34, 1.56, 0.64, 1)', style({ transform: 'scale(1) translateY(0)', opacity: 1 }))
      ]),
      transition(':leave', [
        animate('200ms ease-in', style({ transform: 'scale(0.95) translateY(20px)', opacity: 0 }))
      ])
    ])
  ]
})
export class FormationsComponent implements OnInit {
  private formationService = inject(FormationService);

  formations = signal<FormationItem[]>([]);
  isLoading = signal(false);
  isSaving = signal(false);
  errorMessage = this.formationService.lastError;
  formError = signal<string | null>(null);

  searchQuery = signal('');
  universiteFilter = signal('');
  dureeFilter = signal('');
  statusFilter = signal('');
  isFilterOpen = signal(false);

  isModalOpen = signal(false);
  isDeleteModalOpen = signal(false);
  editingFormation = signal<FormationItem | null>(null);
  viewingFormation = signal<FormationItem | null>(null);
  deletingFormation = signal<FormationItem | null>(null);

  currentStep = signal<1 | 2 | 3>(1);
  viewTab = signal<'apercu' | 'specialites' | 'equivalences'>('apercu');

  currentPage = signal(1);
  itemsPerPage = 5;

  universites = ['IIT', 'ISB'];
  durees = [2, 3, 5];
  statuses: { value: FormationStatus; label: string }[] = [
    { value: 'publie', label: 'Publié' },
    { value: 'brouillon', label: 'Brouillon' },
    { value: 'archive', label: 'Archivé' }
  ];
  tarifTypes = [
    { value: 'fraisNational', label: 'Frais National' },
    { value: 'frais international', label: 'Frais International' }
  ];
  devises = ['DT', '€'];

  formData: {
    nom: string;
    universite: string;
    description: string;
    objectif: string;
    duree: number;
    debouches: string;
    conditionsAdmission: string;
    prerequis: string;
    statut_publication: FormationStatus;
  } = {
    nom: '',
    universite: 'IIT',
    description: '',
    objectif: '',
    duree: 3,
    debouches: '',
    conditionsAdmission: '',
    prerequis: '',
    statut_publication: 'publie'
  };

  specialitesForm: SpecialiteFormItem[] = [];

  private originalTarifIds: number[] = [];
  private originalSpecialiteIds: number[] = [];
  private originalProgrammeIds: number[] = [];
  private originalMatiereIds: number[] = [];

  ngOnInit(): void {
    this.loadFormations();
  }

  loadFormations(): void {
    this.isLoading.set(true);
    this.formationService.getFormations().subscribe(items => {
      if (items !== null) {
        this.formations.set(items);
      } else {
        this.formations.set([]);
      }
      this.isLoading.set(false);
    });
  }

  filteredFormations = computed(() => {
    const q = this.searchQuery().toLowerCase().trim();
    const uni = this.universiteFilter();
    const dur = this.dureeFilter();
    const st = this.statusFilter();

    return this.formations()
      .filter(f => {
        const matchSearch =
          !q ||
          f.nom.toLowerCase().includes(q) ||
          f.universite.toLowerCase().includes(q) ||
          f.description.toLowerCase().includes(q) ||
          (f.debouches || '').toLowerCase().includes(q) ||
          (f.conditionsAdmission || '').toLowerCase().includes(q);
        const matchUni = !uni || f.universite === uni;
        const matchDur = !dur || f.duree === Number(dur);
        const matchStatus = !st || f.statut_publication === st;
        return matchSearch && matchUni && matchDur && matchStatus;
      })
      .sort((a, b) => b.id - a.id);
  });

  filteredCount = computed(() => this.filteredFormations().length);
  totalPages = computed(() => Math.ceil(this.filteredCount() / this.itemsPerPage));
  startIndex = computed(() => (this.currentPage() - 1) * this.itemsPerPage);
  endIndex = computed(() => Math.min(this.startIndex() + this.itemsPerPage, this.filteredCount()));

  paginatedFormations = computed(() => {
    const start = this.startIndex();
    return this.filteredFormations().slice(start, start + this.itemsPerPage);
  });

  getStatusLabel(status?: string): string {
    if (status === 'publie') return 'Publié';
    if (status === 'archive') return 'Archivé';
    return 'Brouillon';
  }

  getPrimaryTarif(f: FormationItem): string {
    const specTarifs = (f.specialites || []).flatMap(s => s.tarifs || []);
    const allTarifs = specTarifs.length > 0 ? specTarifs : (f.tarifs || []);
    if (allTarifs.length === 0) return 'Non défini';
    const nat = allTarifs.find(t => t.type?.toLowerCase().includes('national')) || allTarifs[0];
    return `${nat.montant_9mois} ${nat.devise || 'DT'}`;
  }

  toggleFilter(): void {
    this.isFilterOpen.update(v => !v);
  }

  clearFilters(): void {
    this.universiteFilter.set('');
    this.dureeFilter.set('');
    this.statusFilter.set('');
    this.currentPage.set(1);
    this.isFilterOpen.set(false);
  }

  prevPage(): void {
    if (this.currentPage() > 1) {
      this.currentPage.update(p => p - 1);
    }
  }

  nextPage(): void {
    if (this.currentPage() < this.totalPages()) {
      this.currentPage.update(p => p + 1);
    }
  }

  goToPage(page: number): void {
    if (page >= 1 && page <= this.totalPages()) {
      this.currentPage.set(page);
    }
  }

  private createEmptyTarif(): TarifFormItem {
    return {
      montant_9mois: null,
      type: 'fraisNational',
      Annee: '2026-2027',
      devise: 'DT'
    };
  }

  private createEmptySpecialite(): SpecialiteFormItem {
    return {
      nom: '',
      description: '',
      contact: '',
      tarifs: [this.createEmptyTarif()],
      programmes: []
    };
  }

  openAddModal(): void {
    this.editingFormation.set(null);
    this.formError.set(null);
    this.currentStep.set(1);
    this.formData = {
      nom: '',
      universite: 'IIT',
      description: '',
      objectif: '',
      duree: 3,
      debouches: '',
      conditionsAdmission: '',
      prerequis: '',
      statut_publication: 'publie'
    };
    this.specialitesForm = [this.createEmptySpecialite()];
    this.originalTarifIds = [];
    this.originalSpecialiteIds = [];
    this.originalProgrammeIds = [];
    this.originalMatiereIds = [];
    this.isModalOpen.set(true);
  }

  openEditModal(f: FormationItem): void {
    this.editingFormation.set(f);
    this.formError.set(null);
    this.currentStep.set(1);
    this.formData = {
      nom: f.nom,
      universite: f.universite,
      description: f.description,
      objectif: f.objectif || '',
      duree: f.duree,
      debouches: f.debouches || '',
      conditionsAdmission: f.conditionsAdmission || '',
      prerequis: f.prerequis || '',
      statut_publication: f.statut_publication || 'publie'
    };

    const formationTarifs = f.tarifs || [];
    const unassignedTarifs = formationTarifs.filter(t => !t.specialite_id);

    this.specialitesForm = (f.specialites || []).map((sp, idx) => {
      const spTarifs = (sp.tarifs && sp.tarifs.length > 0)
        ? sp.tarifs
        : formationTarifs.filter(t => t.specialite_id === sp.id);

      const combinedTarifs = idx === 0 && spTarifs.length === 0 ? unassignedTarifs : spTarifs;

      const mappedTarifs: TarifFormItem[] = combinedTarifs.map(t => ({
        id: t.id,
        montant_9mois: t.montant_9mois,
        type: t.type,
        Annee: t.Annee || t.annee || '2026-2027',
        devise: t.devise || 'DT'
      }));

      return {
        id: sp.id,
        nom: sp.nom,
        description: sp.description || '',
        contact: sp.contact || '',
        tarifs: mappedTarifs.length > 0 ? mappedTarifs : [this.createEmptyTarif()],
        programmes: (sp.programmes || []).map(prog => ({
          id: prog.id,
          nom: prog.nom,
          description: prog.description || '',
          semestre: prog.semestre || 1,
          matieres: (prog.matieres || []).map(mat => ({
            id: mat.id,
            nom: mat.nom,
            description: mat.description || '',
            coefficient: mat.coefficient || 1,
            volumeHoraire: mat.volumeHoraire || 42
          }))
        }))
      };
    });

    if (this.specialitesForm.length === 0) {
      const fallback = this.createEmptySpecialite();
      if (unassignedTarifs.length > 0) {
        fallback.tarifs = unassignedTarifs.map(t => ({
          id: t.id,
          montant_9mois: t.montant_9mois,
          type: t.type,
          Annee: t.Annee || t.annee || '2026-2027',
          devise: t.devise || 'DT'
        }));
      }
      this.specialitesForm = [fallback];
    }

    const allOriginalTarifs = [
      ...formationTarifs,
      ...(f.specialites || []).flatMap(sp => sp.tarifs || [])
    ];
    this.originalTarifIds = Array.from(new Set(allOriginalTarifs.map(t => t.id)));
    this.originalSpecialiteIds = (f.specialites || []).map(sp => sp.id);
    this.originalProgrammeIds = (f.specialites || []).flatMap(sp => (sp.programmes || []).map(p => p.id));
    this.originalMatiereIds = (f.specialites || []).flatMap(sp =>
      (sp.programmes || []).flatMap(p => (p.matieres || []).map(m => m.id))
    );

    this.isModalOpen.set(true);
  }

  closeModal(): void {
    this.isModalOpen.set(false);
    this.editingFormation.set(null);
    this.formError.set(null);
  }

  // --- Step Navigation & Validation ---
  validateStep1(): boolean {
    if (this.formData.nom.trim().length < 3) {
      this.formError.set('Le nom de la formation doit contenir au moins 3 caractères.');
      return false;
    }
    if (this.formData.description.trim().length < 10) {
      this.formError.set('La description doit contenir au moins 10 caractères.');
      return false;
    }
    if (!this.formData.duree || this.formData.duree < 1 || this.formData.duree > 7) {
      this.formError.set('La durée doit être comprise entre 1 et 7 ans.');
      return false;
    }
    this.formError.set(null);
    return true;
  }

  validateStep2(): boolean {
    if (this.specialitesForm.length === 0) {
      this.formError.set('Au moins une spécialité avec un tarif est obligatoire.');
      return false;
    }
    for (let sIdx = 0; sIdx < this.specialitesForm.length; sIdx++) {
      const sp = this.specialitesForm[sIdx];
      if (sp.nom.trim().length < 2) {
        this.formError.set(`Le nom de la spécialité #${sIdx + 1} doit contenir au moins 2 caractères.`);
        return false;
      }
      if (!sp.tarifs || sp.tarifs.length === 0) {
        this.formError.set(`Au moins un tarif est obligatoire pour la spécialité "${sp.nom || `#${sIdx + 1}`}".`);
        return false;
      }
      for (let tIdx = 0; tIdx < sp.tarifs.length; tIdx++) {
        const t = sp.tarifs[tIdx];
        if (
          t.montant_9mois === null ||
          t.montant_9mois === undefined ||
          Number(t.montant_9mois) < 0 ||
          Number.isNaN(Number(t.montant_9mois))
        ) {
          this.formError.set(`Le montant du tarif #${tIdx + 1} (${sp.nom}) est obligatoire et doit être positif.`);
          return false;
        }
        if (!t.Annee.trim()) {
          this.formError.set(`L'année universitaire du tarif #${tIdx + 1} (${sp.nom}) est obligatoire.`);
          return false;
        }
      }
    }
    this.formError.set(null);
    return true;
  }

  validateStep3(): boolean {
    for (const sp of this.specialitesForm) {
      for (let pIdx = 0; pIdx < sp.programmes.length; pIdx++) {
        const prog = sp.programmes[pIdx];
        if (prog.nom.trim().length < 2) {
          this.formError.set(`Le nom du programme #${pIdx + 1} (${sp.nom}) doit contenir au moins 2 caractères.`);
          return false;
        }
        for (let mIdx = 0; mIdx < prog.matieres.length; mIdx++) {
          const mat = prog.matieres[mIdx];
          if (mat.nom.trim().length < 2) {
            this.formError.set(`Le nom de la matière #${mIdx + 1} (${prog.nom}) doit contenir au moins 2 caractères.`);
            return false;
          }
        }
      }
    }
    this.formError.set(null);
    return true;
  }

  goToStep(step: 1 | 2 | 3): void {
    const current = this.currentStep();
    if (step > current) {
      if (current === 1 && !this.validateStep1()) return;
      if (step === 3 && !this.validateStep2()) return;
    }
    this.formError.set(null);
    this.currentStep.set(step);
  }

  nextStep(): void {
    const current = this.currentStep();
    if (current === 1) {
      if (this.validateStep1()) this.currentStep.set(2);
    } else if (current === 2) {
      if (this.validateStep2()) this.currentStep.set(3);
    }
  }

  prevStep(): void {
    const current = this.currentStep();
    this.formError.set(null);
    if (current === 2) this.currentStep.set(1);
    else if (current === 3) this.currentStep.set(2);
  }

  // --- Spécialités, Tarifs, Programmes & Matières Dynamic Builders ---
  addSpecialite(): void {
    this.specialitesForm.push(this.createEmptySpecialite());
  }

  removeSpecialite(sIdx: number): void {
    if (this.specialitesForm.length > 1) {
      this.specialitesForm.splice(sIdx, 1);
    }
  }

  addTarif(sIdx: number): void {
    this.specialitesForm[sIdx].tarifs.push(this.createEmptyTarif());
  }

  removeTarif(sIdx: number, tIdx: number): void {
    if (this.specialitesForm[sIdx].tarifs.length > 1) {
      this.specialitesForm[sIdx].tarifs.splice(tIdx, 1);
    }
  }

  addProgramme(sIdx: number): void {
    const nextSem = this.specialitesForm[sIdx].programmes.length + 1;
    this.specialitesForm[sIdx].programmes.push({
      nom: '',
      description: '',
      semestre: Math.min(nextSem, 10),
      matieres: []
    });
  }

  removeProgramme(sIdx: number, pIdx: number): void {
    this.specialitesForm[sIdx].programmes.splice(pIdx, 1);
  }

  addMatiere(sIdx: number, pIdx: number): void {
    this.specialitesForm[sIdx].programmes[pIdx].matieres.push({
      nom: '',
      description: '',
      coefficient: 1,
      volumeHoraire: 42
    });
  }

  removeMatiere(sIdx: number, pIdx: number, mIdx: number): void {
    this.specialitesForm[sIdx].programmes[pIdx].matieres.splice(mIdx, 1);
  }

  // --- View & Delete Modals ---
  openViewModal(f: FormationItem): void {
    this.viewTab.set('apercu');
    this.viewingFormation.set(f);
    this.formationService.getFormationById(f.id).subscribe(detail => {
      if (detail && this.viewingFormation()?.id === f.id) {
        this.viewingFormation.set(detail);
      }
    });
  }

  closeViewModal(): void {
    this.viewingFormation.set(null);
  }

  editFromView(): void {
    const f = this.viewingFormation();
    if (!f) return;
    this.closeViewModal();
    this.openEditModal(f);
  }

  getTarifTypeLabel(type?: string): string {
    const t = (type || '').toLowerCase();
    if (t.includes('international')) return 'Frais International';
    if (t.includes('national')) return 'Frais National';
    return type || 'Tarif';
  }

  getDebouchesList(debouches?: string | null): string[] {
    if (!debouches) return [];
    return debouches
      .split(/[,;•\n]+/)
      .map(s => s.trim())
      .filter(Boolean);
  }

  getFormationOnlyTarifs(f: FormationItem | null): any[] {
    if (!f || !f.tarifs) return [];
    return f.tarifs.filter(t => !t.specialite_id);
  }

  openDeleteModal(f: FormationItem): void {
    this.deletingFormation.set(f);
    this.isDeleteModalOpen.set(true);
  }

  closeDeleteModal(): void {
    this.isDeleteModalOpen.set(false);
    this.deletingFormation.set(null);
  }

  // --- Save Formation + Spécialités + Tarifs + Programmes + Matières ---
  async saveFormation(): Promise<void> {
    if (!this.validateStep1()) {
      this.currentStep.set(1);
      return;
    }
    if (!this.validateStep2()) {
      this.currentStep.set(2);
      return;
    }
    if (!this.validateStep3()) {
      this.currentStep.set(3);
      return;
    }

    const payload: FormationPayload = {
      nom: this.formData.nom.trim(),
      universite: this.formData.universite,
      description: this.formData.description.trim(),
      objectif: this.formData.objectif.trim() || null,
      duree: Number(this.formData.duree) || 3,
      debouches: this.formData.debouches.trim() || null,
      conditionsAdmission: this.formData.conditionsAdmission.trim() || null,
      prerequis: this.formData.prerequis.trim() || null,
      statut_publication: this.formData.statut_publication
    };

    this.isSaving.set(true);
    this.formError.set(null);
    const editing = this.editingFormation();

    try {
      let formationId: number;

      if (editing) {
        const updated = await firstValueFrom(this.formationService.updateFormation(editing.id, payload));
        if (!updated) {
          this.formError.set(this.errorMessage() || 'Erreur lors de la modification de la formation.');
          this.isSaving.set(false);
          return;
        }
        formationId = editing.id;
        await this.syncChildrenOnEdit(formationId);
      } else {
        const created = await firstValueFrom(this.formationService.createFormation(payload));
        if (!created) {
          this.formError.set(this.errorMessage() || 'Erreur lors de la création de la formation.');
          this.isSaving.set(false);
          return;
        }
        formationId = created.id;
        await this.createChildren(formationId);
      }

      const fullFormation = await firstValueFrom(this.formationService.getFormationById(formationId));
      if (fullFormation) {
        if (editing) {
          this.formations.update(list => list.map(item => (item.id === formationId ? fullFormation : item)));
        } else {
          this.formations.update(list => [fullFormation, ...list]);
          this.currentPage.set(1);
        }
      } else {
        this.loadFormations();
      }

      this.isSaving.set(false);
      this.closeModal();
    } catch {
      this.formError.set(this.errorMessage() || 'Une erreur est survenue lors de l’enregistrement.');
      this.isSaving.set(false);
    }
  }

  private async createChildren(formationId: number): Promise<void> {
    for (const sp of this.specialitesForm) {
      const createdSpec = await firstValueFrom(
        this.formationService.createSpecialite(formationId, {
          nom: sp.nom.trim(),
          description: sp.description.trim() || null,
          contact: sp.contact.trim() || null
        })
      );
      if (!createdSpec) continue;

      for (const t of sp.tarifs) {
        await firstValueFrom(
          this.formationService.createSpecialiteTarif(createdSpec.id, {
            montant_9mois: Number(t.montant_9mois),
            type: t.type,
            Annee: t.Annee.trim(),
            devise: t.devise
          })
        );
      }

      for (const prog of sp.programmes) {
        const createdProg = await firstValueFrom(
          this.formationService.createProgramme(createdSpec.id, {
            nom: prog.nom.trim(),
            description: prog.description.trim() || null,
            semestre: Number(prog.semestre) || 1
          })
        );
        if (!createdProg) continue;

        for (const mat of prog.matieres) {
          await firstValueFrom(
            this.formationService.createMatiere(createdProg.id, {
              nom: mat.nom.trim(),
              description: mat.description.trim() || null,
              coefficient: Number(mat.coefficient) || 1,
              volumeHoraire: Number(mat.volumeHoraire) || 42
            })
          );
        }
      }
    }
  }

  private async syncChildrenOnEdit(formationId: number): Promise<void> {
    const keptTarifIds = new Set(
      this.specialitesForm.flatMap(s => s.tarifs.filter(t => t.id).map(t => t.id!))
    );
    const keptSpecIds = new Set(this.specialitesForm.filter(s => s.id).map(s => s.id!));
    const keptProgIds = new Set(
      this.specialitesForm.flatMap(s => s.programmes.filter(p => p.id).map(p => p.id!))
    );
    const keptMatIds = new Set(
      this.specialitesForm.flatMap(s => s.programmes.flatMap(p => p.matieres.filter(m => m.id).map(m => m.id!)))
    );

    for (const oldMatId of this.originalMatiereIds) {
      if (!keptMatIds.has(oldMatId)) {
        await firstValueFrom(this.formationService.deleteMatiere(oldMatId));
      }
    }
    for (const oldProgId of this.originalProgrammeIds) {
      if (!keptProgIds.has(oldProgId)) {
        await firstValueFrom(this.formationService.deleteProgramme(oldProgId));
      }
    }
    for (const oldTarifId of this.originalTarifIds) {
      if (!keptTarifIds.has(oldTarifId)) {
        await firstValueFrom(this.formationService.deleteTarif(oldTarifId));
      }
    }
    for (const oldSpecId of this.originalSpecialiteIds) {
      if (!keptSpecIds.has(oldSpecId)) {
        await firstValueFrom(this.formationService.deleteSpecialite(oldSpecId));
      }
    }

    for (const sp of this.specialitesForm) {
      let specId = sp.id;
      const specPayload = {
        nom: sp.nom.trim(),
        description: sp.description.trim() || null,
        contact: sp.contact.trim() || null
      };
      if (specId) {
        await firstValueFrom(this.formationService.updateSpecialite(specId, specPayload));
      } else {
        const createdSpec = await firstValueFrom(this.formationService.createSpecialite(formationId, specPayload));
        specId = createdSpec?.id;
      }
      if (!specId) continue;

      for (const t of sp.tarifs) {
        const tarifPayload = {
          montant_9mois: Number(t.montant_9mois),
          type: t.type,
          Annee: t.Annee.trim(),
          devise: t.devise,
          specialite_id: specId
        };
        if (t.id) {
          await firstValueFrom(this.formationService.updateTarif(t.id, tarifPayload));
        } else {
          await firstValueFrom(this.formationService.createSpecialiteTarif(specId, tarifPayload));
        }
      }

      for (const prog of sp.programmes) {
        let progId = prog.id;
        const progPayload = {
          nom: prog.nom.trim(),
          description: prog.description.trim() || null,
          semestre: Number(prog.semestre) || 1
        };
        if (progId) {
          await firstValueFrom(this.formationService.updateProgramme(progId, progPayload));
        } else {
          const createdProg = await firstValueFrom(this.formationService.createProgramme(specId, progPayload));
          progId = createdProg?.id;
        }
        if (!progId) continue;

        for (const mat of prog.matieres) {
          const matPayload = {
            nom: mat.nom.trim(),
            description: mat.description.trim() || null,
            coefficient: Number(mat.coefficient) || 1,
            volumeHoraire: Number(mat.volumeHoraire) || 42
          };
          if (mat.id) {
            await firstValueFrom(this.formationService.updateMatiere(mat.id, matPayload));
          } else {
            await firstValueFrom(this.formationService.createMatiere(progId, matPayload));
          }
        }
      }
    }
  }

  confirmDelete(): void {
    const target = this.deletingFormation();
    if (!target) return;

    this.isSaving.set(true);
    this.formationService.deleteFormation(target.id).subscribe(ok => {
      this.isSaving.set(false);
      if (ok) {
        this.formations.update(list => list.filter(f => f.id !== target.id));
        if (this.currentPage() > this.totalPages() && this.totalPages() > 0) {
          this.currentPage.set(this.totalPages());
        }
        this.closeDeleteModal();
      }
    });
  }
}
