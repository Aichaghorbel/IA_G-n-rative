import {
  ChangeDetectorRef,
  Component,
  OnDestroy,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { AuthService } from '../../services/auth.service';
import { OrientationService, Parcours, PublicCampusStats } from '../../services/orientation.service';
import { ChatbotFabComponent } from '../../components/chatbot-fab/chatbot-fab.component';

export type NavSection =
  | 'accueil'
  | 'formations'
  | 'orientation'
  | 'preinscription'
  | 'demandes';

export type Universite = 'IIT' | 'ISB';

interface QuickAccessCard {
  id: NavSection;
  title: string;
  description: string;
  cta: string;
  icon: 'book' | 'graduation-cap' | 'clipboard';
}

interface SpotlightEvent {
  id: string;
  icon: 'sparkles' | 'rocket';
  title: string;
  summary: string;
  image: string;
  imageAlt: string;
}

interface OrientationTrack {
  id: string;
  label: string;
  matchedCount: number;
  previewBadge: string;
  previewQuote: string;
  highlightPrograms: string[];
  questions: string[];
}

@Component({
  selector: 'app-acceuil',
  standalone: true,
  imports: [CommonModule, LucideAngularModule, ChatbotFabComponent],
  templateUrl: './acceuil.component.html',
  styleUrls: ['./acceuil.component.css'],
})
export class AcceuilComponent implements OnInit, OnDestroy {
  private readonly router = inject(Router);
  private readonly authService = inject(AuthService);
  private readonly orientationService = inject(OrientationService);
  private readonly cdr = inject(ChangeDetectorRef);

  protected readonly currentYear = new Date().getFullYear();

  protected readonly assets = {
    iitEngineeringLab: 'assets/images/ing.jpg',
    isbBusinessCampus: 'assets/images/isb_campus.webp',
    studioImage: 'assets/images/ai_orientation_studio.webp',
  };

  protected readonly parcoursList = this.orientationService.parcoursList;
  protected readonly candidateMe = signal<any | null>(null);
  protected readonly publicStats = signal<PublicCampusStats | null>(null);
  protected readonly authUser = this.authService.user;

  protected readonly schoolsCount = computed(() => this.publicStats()?.schools_count ?? 2);
  protected readonly ragDocumentsCount = computed(() => this.publicStats()?.rag_documents_count ?? 0);
  protected readonly campusContact = computed(() =>
    this.publicStats()?.contact ?? {
      campus_label: 'Campus IIT & ISB Sfax',
      adresse: '',
      telephone: '',
      email: 'contact@smartcampus.tn',
    },
  );

  protected readonly totalFormations = computed(() =>
    this.parcoursList().length || (this.publicStats()?.total_formations ?? 0),
  );
  protected readonly iitFormations = computed(() =>
    this.parcoursList().filter((p) => p.universite === 'IIT'),
  );
  protected readonly isbFormations = computed(() =>
    this.parcoursList().filter((p) => p.universite === 'ISB'),
  );
  protected readonly iitCount = computed(() => this.iitFormations().length);
  protected readonly isbCount = computed(() => this.isbFormations().length);
  protected readonly iitSpecialitesCount = computed(() =>
    this.iitFormations().reduce((sum, p) => sum + (p.specialites?.length ?? 0), 0),
  );
  protected readonly isbSpecialitesCount = computed(() =>
    this.isbFormations().reduce((sum, p) => sum + (p.specialites?.length ?? 0), 0),
  );

  protected readonly iitCategoriesLabel = computed(() =>
    this.buildCategoriesLabel(
      this.iitFormations(),
      'Ingénierie · Architecture · Licence · Master · Préparatoire',
    ),
  );
  protected readonly isbCategoriesLabel = computed(() =>
    this.buildCategoriesLabel(
      this.isbFormations(),
      'Management · Finance · Business Intelligence · Droit',
    ),
  );
  protected readonly iitPreviewPrograms = computed(() => this.iitFormations().slice(0, 3));
  protected readonly isbPreviewPrograms = computed(() => this.isbFormations().slice(0, 3));

  protected readonly authRole = computed<'student' | 'admin' | 'enseignant' | null>(
    () => this.authService.user()?.role ?? null,
  );
  protected readonly userMode = computed<'etudiant' | 'visiteur'>(() =>
    this.authRole() === 'student' ? 'etudiant' : 'visiteur',
  );

  protected readonly profile = computed(() => {
    const u = this.authService.user();
    const me = this.candidateMe();
    const prenom = me?.prenom || (u?.name ? u.name.split(' ')[0] : 'Candidat');
    return {
      prenom,
      dernierDiplome: me?.dernierDiplomeObtenu || '',
      anneeObtention: me?.anneeObtention || '',
      hasPreregistration: Boolean(me?.preregistration_id),
      preinscriptionStatut: me?.preinscription_statut || null,
      qcmScore: typeof me?.qcm_score === 'number' ? Math.round(me.qcm_score) : null,
      qcmNiveau: me?.qcm_niveau || null,
      diplomeSouhaite: me?.diplomeSouhaite || null,
    };
  });

  /* ── Quick Access Cards (adaptées au catalogue réel et à l'utilisateur connecté) ── */
  protected readonly quickAccessCards = computed<QuickAccessCard[]>(() => {
    const total = this.totalFormations();
    const prof = this.profile();
    const isStudent = this.userMode() === 'etudiant';

    const formationsDesc =
      total > 0
        ? `Explorez les ${total} formation${total > 1 ? 's' : ''} publiée${total > 1 ? 's' : ''} à l’IIT et à l’ISB (prépa, licences, ingénierie, mastères).`
        : 'Explorez les cycles préparatoires, licences, diplômes d’ingénieur et mastères de l’IIT et de l’ISB.';

    const orientationDesc =
      isStudent && prof.qcmScore !== null
        ? `Dernier QCM : ${prof.qcmScore} % (${prof.qcmNiveau || 'Évalué'}). Poursuivez votre orientation avec SmartCampus AI.`
        : 'Obtenez des recommandations académiques personnalisées grâce à l’assistant IA.';

    const preinscriptionCard: QuickAccessCard =
      isStudent && prof.hasPreregistration
        ? {
            id: 'demandes',
            title: 'Ma candidature',
            description: `Votre dossier de préinscription est actuellement « ${prof.preinscriptionStatut || 'En cours'} ». Consultez votre suivi.`,
            cta: 'Voir mon tableau de bord',
            icon: 'clipboard',
          }
        : {
            id: 'preinscription',
            title: 'Préinscription',
            description:
              'Constituez votre dossier d’admission en ligne et devenez candidat officiel.',
            cta: 'Ouvrir le formulaire',
            icon: 'clipboard',
          };

    return [
      {
        id: 'formations',
        title: 'Découvrir les formations',
        description: formationsDesc,
        cta: 'Parcourir le catalogue',
        icon: 'book',
      },
      {
        id: 'orientation',
        title: 'Orientation intelligente',
        description: orientationDesc,
        cta: isStudent && prof.qcmScore !== null ? 'Continuer avec l’IA' : 'Démarrer l’orientation',
        icon: 'graduation-cap',
      },
      preinscriptionCard,
    ];
  });

  /* ── Campus Spotlight Slider (alimenté en direct par GET /api/v1/stats/public) ── */
  protected readonly spotlightEvents = computed<SpotlightEvent[]>(() => {
    const highlights = this.publicStats()?.highlights ?? [];
    if (highlights.length > 0) {
      return highlights.map((h) => ({
        id: h.id,
        icon: h.icon === 'rocket' ? 'rocket' : 'sparkles',
        title: h.title,
        summary: h.summary,
        image: h.image,
        imageAlt: h.image_alt,
      }));
    }
    return [
      {
        id: 'campus-live-loading',
        icon: 'sparkles',
        title: 'Vie du Campus NAU · IIT & ISB Sfax',
        summary:
          'Chargement des actualités et données du campus depuis le portail SmartCampus...',
        image: 'assets/images/hero_campus_iit.jpg',
        imageAlt: 'Campus universitaire moderne IIT & ISB à Sfax',
      },
    ];
  });

  protected currentSlideIndex = 0;
  protected isSpotlightPaused = false;
  protected failedSpotlightImages = new Set<string>();
  private autoplayTimer?: ReturnType<typeof setInterval>;

  protected get activeSlide(): SpotlightEvent {
    const slides = this.spotlightEvents();
    const safeIdx = Math.min(this.currentSlideIndex, Math.max(0, slides.length - 1));
    return slides[safeIdx];
  }

  protected get totalSlides(): number {
    return this.spotlightEvents().length;
  }

  /* ── AI Orientation FAQ (construit dynamiquement depuis le catalogue PostgreSQL) ── */
  protected readonly tracks = computed<OrientationTrack[]>(() => {
    const formations = this.parcoursList();
    if (formations.length === 0) {
      return [
        {
          id: 'catalogue',
          label: 'Catalogue en cours',
          matchedCount: 0,
          previewBadge: 'Synchronisation avec le catalogue PostgreSQL...',
          previewQuote:
            'Interrogez SmartCampus AI sur nos cycles préparatoires, licences, diplômes d’ingénieur, architecture ou mastères.',
          highlightPrograms: ['IIT & ISB Sfax'],
          questions: [
            "Quelles sont les étapes du parcours d'admission via la plateforme SmartCampus AI et combien de temps dure l'entretien ?",
            "Quelles sont les trois spécialités proposées dans le Cycle Ingénieur Génie Informatique de l'IIT et quelle accréditation possède ce diplôme ?",
            "Quelles spécialités peut-on suivre en Licence Nationale en Gestion à l'ISB ?",
          ],
        },
      ];
    }

    const grouped = new Map<string, Parcours[]>();
    for (const f of formations) {
      const key = f.type || 'Formation';
      const list = grouped.get(key) ?? [];
      list.push(f);
      grouped.set(key, list);
    }

    const trackList: OrientationTrack[] = [];
    grouped.forEach((items, typeLabel) => {
      const id = typeLabel
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[^a-z0-9]+/g, '-');
      const unis = Array.from(new Set(items.map((p) => p.universite))).join(' & ');
      const durations = Array.from(new Set(items.map((p) => p.duree).filter(Boolean))).join(', ');
      const countLabel = `${items.length} programme${items.length > 1 ? 's' : ''} publié${items.length > 1 ? 's' : ''}`;
      const previewBadge = `${typeLabel} · ${unis}${durations ? ` (${durations})` : ''} · ${countLabel}`;

      const primary = items[0];
      const descClean = (primary.description || '').trim();
      const shortDesc = descClean.length > 180 ? `${descClean.slice(0, 177)}...` : descClean;
      const tarifNote = primary.tarifMinLabel ? ` Tarif indicatif : ${primary.tarifMinLabel}.` : '';
      const previewQuote = shortDesc
        ? `${shortDesc}${tarifNote}`
        : `${primary.nom} (${primary.universite})${tarifNote}`;

      const specs = items.flatMap((p) => p.specialites ?? []);
      const programHighlights = items.map((p) => (p.duree ? `${p.nom} (${p.duree})` : p.nom));
      const highlightPrograms = Array.from(new Set([...programHighlights, ...specs])).slice(0, 3);

      const questions = [
        `Quelles sont les conditions d'admission et matières de « ${primary.nom} » (${primary.universite}) ?`,
        `Quels sont les frais de scolarité et équivalences pour ${primary.nom} ?`,
        `Quels sont les débouchés professionnels après ${primary.nom} (${primary.universite}) ?`,
      ];

      trackList.push({
        id,
        label: typeLabel,
        matchedCount: items.length,
        previewBadge,
        previewQuote,
        highlightPrograms,
        questions,
      });
    });

    return trackList;
  });

  protected selectedTrackId = signal<string>('ingenierie');
  protected studioImageFailed = false;

  protected readonly activeTrack = computed(
    () =>
      this.tracks().find((track) => track.id === this.selectedTrackId()) ??
      this.tracks()[0],
  );

  /* ── Footer Links ── */
  protected readonly footerNavLinks = computed<{ id: NavSection; label: string }[]>(() => {
    const links: { id: NavSection; label: string }[] = [
      { id: 'accueil', label: 'Accueil' },
      { id: 'formations', label: 'Catalogue des formations' },
      { id: 'orientation', label: 'Orientation intelligente & QCM' },
      { id: 'preinscription', label: 'Préinscription en ligne' },
    ];
    if (this.userMode() === 'etudiant') {
      links.push({ id: 'demandes', label: 'Mon espace candidat' });
    }
    return links;
  });

  ngOnInit(): void {
    this.orientationService.loadFormations();
    this.orientationService.getPublicCampusStats().subscribe((stats) => {
      if (stats) {
        this.publicStats.set(stats);
        this.currentSlideIndex = 0;
        this.cdr.markForCheck();
      }
    });
    if (this.authRole() === 'student') {
      this.orientationService.getMyCandidateProfile().subscribe((me) => {
        if (me) {
          this.candidateMe.set(me);
        }
      });
    }
    this.startAutoplay();
  }

  private buildCategoriesLabel(items: Parcours[], fallback: string): string {
    if (items.length === 0) return fallback;
    const uniqueTypes = Array.from(new Set(items.map((p) => p.type)));
    return uniqueTypes.join(' · ');
  }

  ngOnDestroy(): void {
    this.stopAutoplay();
  }

  /* ── Spotlight Controls ── */
  protected setSpotlightPaused(paused: boolean): void {
    this.isSpotlightPaused = paused;
    if (paused) {
      this.stopAutoplay();
    } else {
      this.startAutoplay();
    }
  }

  protected prevSlide(): void {
    this.currentSlideIndex =
      this.currentSlideIndex === 0
        ? this.totalSlides - 1
        : this.currentSlideIndex - 1;
    this.restartAutoplay();
  }

  protected nextSlide(): void {
    this.currentSlideIndex =
      this.currentSlideIndex === this.totalSlides - 1
        ? 0
        : this.currentSlideIndex + 1;
    this.restartAutoplay();
  }

  protected goToSlide(index: number): void {
    this.currentSlideIndex = index;
    this.restartAutoplay();
  }

  protected onSpotlightKeydown(event: KeyboardEvent): void {
    if (event.key === 'ArrowLeft') this.prevSlide();
    if (event.key === 'ArrowRight') this.nextSlide();
  }

  protected onSpotlightImageError(slideId: string): void {
    this.failedSpotlightImages.add(slideId);
  }

  private startAutoplay(): void {
    this.stopAutoplay();
    if (
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      return;
    }
    if (this.isSpotlightPaused) return;

    this.autoplayTimer = setInterval(() => {
      this.currentSlideIndex =
        this.currentSlideIndex === this.totalSlides - 1
          ? 0
          : this.currentSlideIndex + 1;
      this.cdr.markForCheck();
    }, 6500);
  }

  private stopAutoplay(): void {
    if (this.autoplayTimer) {
      clearInterval(this.autoplayTimer);
      this.autoplayTimer = undefined;
    }
  }

  private restartAutoplay(): void {
    if (!this.isSpotlightPaused) {
      this.startAutoplay();
    }
  }

  /* ── Navigation & Assistant ── */
  protected onNavigate(section: NavSection): void {
    const routeMap: Record<NavSection, string> = {
      accueil: '/',
      formations: '/formations',
      orientation: '/chatbot',
      preinscription: '/preinscription',
      demandes: '/student/dashboard',
    };
    this.router.navigate([routeMap[section]]);
  }

  protected onFilterUniversity(univ: Universite): void {
    this.router.navigate(['/formations'], { queryParams: { univ } });
  }

  protected onOpenAssistant(starterPrompt?: string): void {
    this.router.navigate(
      ['/chatbot'],
      starterPrompt ? { queryParams: { prompt: starterPrompt } } : undefined,
    );
  }

  protected askAboutActiveTrack(): void {
    const t = this.activeTrack();
    this.onOpenAssistant(
      `Je suis intéressé(e) par la formation « ${t.label} » (${t.highlightPrograms.join(', ')}). Peux-tu m’orienter ?`,
    );
  }

  protected onOpenPortal(portalRole: 'student' | 'enseignant' | 'admin'): void {
    if (this.authRole() === portalRole) {
      const targetMap: Record<'student' | 'enseignant' | 'admin', string> = {
        student: '/student/dashboard',
        enseignant: '/enseignant/dashboard',
        admin: '/admin/dashboard',
      };
      this.router.navigate([targetMap[portalRole]]);
      return;
    }
    this.router.navigate(['/login']);
  }

  protected onOpenAuthModal(): void {
    this.router.navigate(['/login']);
  }
}
