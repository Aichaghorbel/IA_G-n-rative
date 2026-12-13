import { Component, signal, computed, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule } from 'lucide-angular';
import { animate, style, transition, trigger } from '@angular/animations';
import { AdminDocument, DocumentService, DocumentStatus } from '../../../services/document.service';

@Component({
  selector: 'app-documents',
  standalone: true,
  imports: [CommonModule, FormsModule, LucideAngularModule],
  templateUrl: './documents.component.html',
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
export class DocumentsComponent implements OnInit {
  private documentService = inject(DocumentService);

  documents = signal<AdminDocument[]>([]);

  isLoading = signal(false);
  isSaving = signal(false);
  errorMessage = this.documentService.lastError;
  selectedFile = signal<File | null>(null);
  searchQuery = signal('');
  categoryFilter = signal('');
  statusFilter = signal('');
  isFilterOpen = signal(false);
  isModalOpen = signal(false);
  isDeleteModalOpen = signal(false);
  editingDoc = signal<AdminDocument | null>(null);
  viewingDoc = signal<AdminDocument | null>(null);
  currentPage = signal(1);
  itemsPerPage = 5;

  ngOnInit(): void {
    this.documentService.getFormations().subscribe(() => {
      this.loadDocuments();
    });
  }

  loadDocuments(): void {
    this.isLoading.set(true);
    this.documentService.getDocuments().subscribe(apiDocs => {
      if (apiDocs !== null) {
        this.documents.set(apiDocs);
      } else {
        this.documents.set([]);
      }
      this.isLoading.set(false);
    });
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] || null;
    this.selectedFile.set(file);
    if (file && !this.formData.title) {
      this.formData.title = file.name.replace(/\.[^/.]+$/, '');
    }
  }

  formData: {
    title: string;
    description: string;
    category: string;
    formationId: number | null;
    status: DocumentStatus;
  } = {
    title: '',
    description: '',
    category: 'Guide',
    formationId: null,
    status: 'Publié'
  };

  categories = ['Guide', 'Formation'];
  statuses: DocumentStatus[] = ['Publié', 'Brouillon', 'Archivé'];
  formations = this.documentService.formations;

  filteredDocs = computed(() => {
    const q = this.searchQuery().toLowerCase();
    const cat = this.categoryFilter();
    const st = this.statusFilter();
    return this.documents()
      .filter(d => {
        const ms =
          d.title.toLowerCase().includes(q) ||
          d.category.toLowerCase().includes(q) ||
          d.formation.toLowerCase().includes(q) ||
          d.version.toLowerCase().includes(q);
        const mc = !cat || d.category === cat;
        const mst = !st || d.status === st;
        return ms && mc && mst;
      })
      .sort((a, b) => b.id - a.id);
  });

  filteredCount = computed(() => this.filteredDocs().length);
  totalPages = computed(() => Math.ceil(this.filteredCount() / this.itemsPerPage));
  startIndex = computed(() => (this.currentPage() - 1) * this.itemsPerPage);
  endIndex = computed(() => Math.min(this.startIndex() + this.itemsPerPage, this.filteredCount()));

  paginatedDocs = computed(() => {
    const start = this.startIndex();
    return this.filteredDocs().slice(start, start + this.itemsPerPage);
  });

  pageNumbers = computed(() => {
    const total = this.totalPages();
    const current = this.currentPage();
    let start = Math.max(1, current - 2);
    let end = Math.min(total, start + 4);
    if (end - start < 4) {
      start = Math.max(1, end - 4);
    }
    return Array.from({ length: Math.max(0, end - start + 1) }, (_, i) => start + i);
  });

  toggleFilter() { this.isFilterOpen.update(v => !v); }
  
  clearFilters() {
    this.categoryFilter.set('');
    this.statusFilter.set('');
    this.isFilterOpen.set(false);
    this.currentPage.set(1);
  }

  openAddModal() {
    this.editingDoc.set(null);
    this.selectedFile.set(null);
    const defaultFormationId = this.formations()[0]?.id ?? null;
    this.formData = {
      title: '',
      description: '',
      category: 'Guide',
      formationId: defaultFormationId,
      status: 'Publié'
    };
    this.isModalOpen.set(true);
  }

  openEditModal(doc: AdminDocument) {
    this.editingDoc.set(doc);
    this.selectedFile.set(null);
    this.formData = {
      title: doc.title,
      description: doc.description || '',
      category: doc.category,
      formationId: doc.formationId ?? doc.parcoursId ?? this.formations()[0]?.id ?? null,
      status: doc.status || 'Publié'
    };
    this.isModalOpen.set(true);
  }

  openDeleteModal(doc: AdminDocument) {
    this.editingDoc.set(doc);
    this.isDeleteModalOpen.set(true);
  }

  openViewModal(doc: AdminDocument) {
    this.viewingDoc.set(doc);
  }

  closeViewModal() {
    this.viewingDoc.set(null);
  }

  private incrementVersion(version: string): string {
    const match = version.match(/^v?(\d+)\.(\d+)$/);
    if (!match) return '1.1';
    const major = Number(match[1]);
    const minor = Number(match[2]) + 1;
    return `${major}.${minor}`;
  }

  handleSave() {
    const selectedFormation = this.formations().find(f => f.id === this.formData.formationId);
    const formationName = selectedFormation?.nom || '';

    if (this.editingDoc()) {
      const target = this.editingDoc()!;
      const nextVersion = this.incrementVersion(target.version);
      const updatedMeta = {
        title: this.formData.title,
        description: this.formData.description,
        category: this.formData.category,
        formationId: this.formData.formationId,
        formation: formationName || target.formation,
        version: nextVersion,
        status: this.formData.status
      };

      this.isSaving.set(true);
      this.documentService.updateDocument(target.id, updatedMeta).subscribe(updatedDoc => {
        this.isSaving.set(false);
        if (updatedDoc) {
          this.documents.update(docs => docs.map(d =>
            d.id === target.id ? updatedDoc : d
          ));
        }
        this.isModalOpen.set(false);
      });
      return;
    }

    const file = this.selectedFile();
    if (!file) {
      this.documentService.lastError.set('Veuillez sélectionner un fichier (PDF, TXT, HTML) pour l’ajouter dans la base.');
      this.isModalOpen.set(false);
      return;
    }

    const meta = {
      title: this.formData.title || file.name.replace(/\.[^/.]+$/, '') || 'Nouveau Document',
      description: this.formData.description || '',
      category: this.formData.category,
      formationId: this.formData.formationId,
      formation: formationName,
      version: '1.0',
      status: this.formData.status
    };

    this.isSaving.set(true);
    this.documentService.uploadDocument(file, meta).subscribe(createdDoc => {
      this.isSaving.set(false);
      if (createdDoc) {
        this.documents.update(docs => [createdDoc, ...docs]);
      }
      this.isModalOpen.set(false);
    });
  }

  handleDelete() {
    const target = this.editingDoc();
    if (target) {
      this.documentService.deleteDocument(target.id).subscribe(() => {
        this.documents.update(docs => docs.filter(d => d.id !== target.id));
        this.isDeleteModalOpen.set(false);
      });
    } else {
      this.isDeleteModalOpen.set(false);
    }
  }

  prevPage() { if (this.currentPage() > 1) this.currentPage.update(v => v - 1); }
  nextPage() { if (this.currentPage() < this.totalPages()) this.currentPage.update(v => v + 1); }
  goToPage(p: number) { this.currentPage.set(p); }
}
