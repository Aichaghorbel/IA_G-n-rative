import { Component, signal, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { LucideAngularModule } from 'lucide-angular';
import { trigger, transition, animate, style } from '@angular/animations';
import { UniHelpLogoComponent } from '../../../components/uni-help-logo/uni-help-logo.component';
import { AuthLayoutComponent } from '../../../layouts/auth-layout/auth-layout.component';
import { AuthService } from '../../../services/auth.service';
import { OrientationService } from '../../../services/orientation.service';

@Component({
  selector: 'app-preinscription',
  standalone: true,
  imports: [CommonModule, RouterModule, FormsModule, LucideAngularModule, UniHelpLogoComponent, AuthLayoutComponent],
  animations: [
    trigger('stepTransition', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateX(20px)' }),
        animate('0.3s ease-out', style({ opacity: 1, transform: 'translateX(0)' }))
      ]),
      transition(':leave', [
        animate('0.3s ease-in', style({ opacity: 0, transform: 'translateX(-20px)' }))
      ])
    ])
  ],
  templateUrl: './preinscription.component.html'
})
export class PreinscriptionComponent implements OnInit {
  private routeFormationId: number | null = null;
  step = signal<number>(1);
  error = signal<string>('');
  isSubmitting = signal<boolean>(false);
  showPassword = signal<boolean>(false);
  showCountryDropdown = signal<boolean>(false);
  showSexDropdown = signal<boolean>(false);
  showLastDiplomaDropdown = signal<boolean>(false);

  showUniversityDropdown = signal<boolean>(false);
  showDesiredDiplomaDropdown = signal<boolean>(false);
  showLevelDropdown = signal<boolean>(false);
  showCourseTimeDropdown = signal<boolean>(false);
  showKnownByDropdown = signal<boolean>(false);

  countrySearch = '';
  sexSearch = '';
  lastDiplomaSearch = '';
  universitySearch = '';
  desiredDiplomaSearch = '';
  levelSearch = '';
  courseTimeSearch = '';
  knownBySearch = '';

  sexOptions = ['Homme', 'Femme'];
  diplomaOptions = ['Baccalauréat', 'Prépa', 'Licence', 'Master'];
  universityOptions = ['ISB', 'IIT'];
  levelOptions = ['1', '2', '3'];
  courseTimeOptions = ['Cours de jour', 'Cours de soir'];
  knownByOptions = [
    { label: 'Réseaux sociaux', icon: 'globe' },
    { label: 'Amis / Parents', icon: 'users' },
    { label: 'Site web', icon: 'globe' },
    { label: 'SMS', icon: 'message-square' },
    { label: 'Press', icon: 'file-text' },
    { label: 'Foire', icon: 'building' },
    { label: 'Tourné Lycée', icon: 'map-pin' },
    { label: 'Événement', icon: 'calendar' },
    { label: 'Email', icon: 'mail' },
    { label: 'Radio/TV', icon: 'megaphone' },
    { label: 'Autre', icon: 'plus' },
  ];

  formData = {
    firstName: '',
    lastName: '',
    email: '',
    password: '',
    cinPassport: '',
    country: '',
    birthDate: '',
    sex: '',
    phone: '',
    address: '',
    lastDiploma: '',
    diplomaYear: '',
    university: '',
    desiredDiploma: '',
    level: '',
    courseTime: '',
    knownBy: '',
  };

  countries = [
    'Afghanistan', 'Afrique du Sud', 'Albanie', 'Algérie', 'Allemagne', 'Andorre', 'Angola',
    'Antigua-et-Barbuda', 'Arabie saoudite', 'Argentine', 'Arménie', 'Australie', 'Autriche',
    'Azerbaïdjan', 'Bahamas', 'Bahreïn', 'Bangladesh', 'Barbade', 'Belgique', 'Belize', 'Bénin',
    'Bhoutan', 'Biélorussie', 'Birmanie', 'Bolivie', 'Bosnie-Herzégovine', 'Botswana', 'Brésil',
    'Brunei', 'Bulgarie', 'Burkina Faso', 'Burundi', 'Cambodge', 'Cameroun', 'Canada', 'Cap-Vert',
    'Chili', 'Chine', 'Chypre', 'Colombie', 'Comores', 'Congo', 'République démocratique du Congo',
    'Corée du Nord', 'Corée du Sud', 'Costa Rica', "Côte d'Ivoire", 'Croatie', 'Cuba', 'Danemark',
    'Djibouti', 'Dominique', 'Égypte', 'Émirats arabes unis', 'Équateur', 'Érythrée', 'Espagne',
    'Estonie', 'Eswatini', 'États-Unis', 'Éthiopie', 'Fidji', 'Finlande', 'France', 'Gabon',
    'Gambie', 'Géorgie', 'Ghana', 'Grèce', 'Grenade', 'Guatemala', 'Guinée', 'Guinée-Bissau',
    'Guinée équatoriale', 'Guyana', 'Haïti', 'Honduras', 'Hongrie', 'Îles Marshall', 'Îles Salomon',
    'Inde', 'Indonésie', 'Irak', 'Iran', 'Irlande', 'Islande', 'Israël', 'Italie', 'Jamaïque', 'Japon',
    'Jordanie', 'Kazakhstan', 'Kenya', 'Kirghizistan', 'Kiribati', 'Koweït', 'Laos', 'Lesotho',
    'Lettonie', 'Liban', 'Libéria', 'Libye', 'Liechtenstein', 'Lituanie', 'Luxembourg', 'Macédoine du Nord',
    'Madagascar', 'Malaisie', 'Malawi', 'Maldives', 'Mali', 'Malte', 'Maroc', 'Maurice', 'Mauritanie',
    'Mexique', 'Micronésie', 'Moldavie', 'Monaco', 'Mongolie', 'Monténégro', 'Mozambique', 'Namibie',
    'Nauru', 'Népal', 'Nicaragua', 'Niger', 'Nigeria', 'Norvège', 'Nouvelle-Zélande', 'Oman', 'Ouganda',
    'Ouzbékistan', 'Pakistan', 'Palaos', 'Panama', 'Papouasie-Nouvelle-Guinée', 'Paraguay', 'Pays-Bas',
    'Pérou', 'Philippines', 'Pologne', 'Portugal', 'Qatar', 'République centrafricaine',
    'République dominicaine', 'République tchèque', 'Roumanie', 'Royaume-Uni', 'Russie', 'Rwanda',
    'Saint-Christophe-et-Niévès', 'Saint-Marin', 'Saint-Vincent-et-les-Grenadines', 'Sainte-Lucie',
    'Salvador', 'Samoa', 'Sao Tomé-et-Principe', 'Sénégal', 'Serbie', 'Seychelles', 'Sierra Leone',
    'Singapour', 'Slovaquie', 'Slovénie', 'Somalie', 'Soudan', 'Soudan du Sud', 'Sri Lanka', 'Suède',
    'Suisse', 'Suriname', 'Syrie', 'Tadjikistan', 'Tanzanie', 'Tchad', 'Thaïlande', 'Timor oriental',
    'Togo', 'Tonga', 'Trinité-et-Tobago', 'Tunisie', 'Turkménistan', 'Turquie', 'Tuvalu', 'Ukraine',
    'Uruguay', 'Vanuatu', 'Vatican', 'Venezuela', 'Vietnam', 'Yémen', 'Zambie', 'Zimbabwe'
  ];
  diplomasByUniversity: Record<string, Array<{ type: 'header' | 'item'; text: string }>> = {
    ISB: [
      { type: 'header', text: 'Licences' },
      { type: 'item', text: 'Licence in Business Administration (ENG)' },
      { type: 'item', text: 'Licence en Business Intelligence (Bilingue)' },
      { type: 'item', text: 'Licence Nationale en Gestion (FR)' },
      { type: 'item', text: 'Licence Nationale en Comptabilité (FR)' },
      { type: 'item', text: 'Licence Nationale en Droit Privé (FR)' },
      { type: 'item', text: 'Licence Nationale en Droit des Affaires (FR)' },
      { type: 'item', text: 'Licence en science économique : Business Economics (with AI) (FR)' },
      { type: 'item', text: 'Licence en science économique : Transport et Logistique (FR)' },

      { type: 'header', text: 'Masters' },
      { type: 'item', text: 'Master in Business Administration (MBA) (ENG)' },
      { type: 'item', text: 'Mastère en Marketing Digital (FR)' },
      { type: 'item', text: 'Master en Comptabilité (FR)' },
      { type: 'item', text: 'Mastère Finance d’Entreprise et Ingénierie Financière (FR)' },
      { type: 'item', text: 'Master of Science (MSc) in Digital Marketing (ENG)' },
      { type: 'item', text: 'Master of Science (MSc) in Finance (ENG)' },
      { type: 'item', text: 'Master en Droit (FR)' },
    ],
    IIT: [
      { type: 'header', text: 'Préparatoire' },
      { type: 'item', text: 'Cycle Préparatoire' },

      { type: 'header', text: 'Licence' },
      { type: 'item', text: 'Licence en Informatique : Génie Logiciel et Système d’Information' },
      { type: 'item', text: 'Licence en Génie Industriel : Management des Systèmes Industriels' },

      { type: 'header', text: 'Masters' },
      { type: 'item', text: 'Master Industrie 4.0' },

      { type: 'header', text: 'Ingénierie' },
      { type: 'item', text: 'Génie Civil' },
      { type: 'item', text: 'Génie des Procédés' },
      { type: 'item', text: 'Génie Mécanique' },
      { type: 'item', text: 'Génie Industriel' },
      { type: 'item', text: 'Génie des Télécommunications' },
      { type: 'item', text: 'Génie Informatique' },

      { type: 'header', text: 'Architecture' },
      { type: 'item', text: 'Architecture' },
    ],
  };

  private orientationService = inject(OrientationService);

  constructor(
    private authService: AuthService,
    private router: Router,
    private route: ActivatedRoute
  ) {
    const fId = Number(this.route.snapshot.queryParamMap.get('formationId') || '0');
    if (fId > 0) this.routeFormationId = fId;
    const uni = this.route.snapshot.queryParamMap.get('uni');
    const filiere = this.route.snapshot.queryParamMap.get('filiere');
    if (uni && this.universityOptions.includes(uni)) {
      this.formData.university = uni;
      this.universitySearch = uni;
    }
    if (filiere) {
      this.formData.desiredDiploma = filiere;
      this.desiredDiplomaSearch = filiere;
    }
  }

  ngOnInit(): void {
    this.orientationService.loadFormations();
    const u = this.isLoggedIn() ? this.authService.user() : null;
    if (u) {
      const parts = (u.name || '').trim().split(/\s+/);
      this.formData.firstName = parts[0] || this.formData.firstName;
      this.formData.lastName = parts.slice(1).join(' ') || this.formData.lastName;
      this.formData.email = u.email || this.formData.email;
      this.orientationService.getMyCandidateProfile().subscribe(me => {
        if (!me) return;
        this.formData.firstName = me.prenom || this.formData.firstName;
        this.formData.lastName = me.nom || this.formData.lastName;
        this.formData.email = me.email || this.formData.email;
        this.formData.cinPassport = me.CIN || me.passport || this.formData.cinPassport;
        this.formData.country = me.pays || this.formData.country;
        this.countrySearch = this.formData.country;
        this.formData.birthDate = me.dateNaissance || this.formData.birthDate;
        this.formData.sex = me.sexe || this.formData.sex;
        this.sexSearch = this.formData.sex;
        this.formData.phone = me.telephone || this.formData.phone;
        this.formData.address = me.adresse || this.formData.address;
        this.formData.lastDiploma = me.dernierDiplomeObtenu || this.formData.lastDiploma;
        this.lastDiplomaSearch = this.formData.lastDiploma;
        this.formData.diplomaYear = me.anneeObtention || this.formData.diplomaYear;
        if (!this.formData.university && me.universite) {
          this.formData.university = me.universite;
          this.universitySearch = me.universite;
        }
        if (!this.formData.desiredDiploma && me.diplomeSouhaite) {
          this.formData.desiredDiploma = me.diplomeSouhaite;
          this.desiredDiplomaSearch = me.diplomeSouhaite;
        }
        if (me.niveau) {
          this.formData.level = String(me.niveau);
          this.levelSearch = this.formData.level;
        }
        if (me.cours) {
          this.formData.courseTime = me.cours;
          this.courseTimeSearch = me.cours;
        }
        if (me.sourceConnaissanceUniversite) {
          this.formData.knownBy = me.sourceConnaissanceUniversite;
          this.knownBySearch = me.sourceConnaissanceUniversite;
        }
      });
    }
  }

  get filteredCountries() {
    return this.countries.filter(c => c.toLowerCase().includes(this.countrySearch.toLowerCase()));
  }

  get filteredSexOptions() {
    return this.sexOptions.filter(s => s.toLowerCase().includes(this.sexSearch.toLowerCase()));
  }

  get progressPercentage() {
    return this.step() === 5 ? 100 : Math.round(((this.step() - 1) / 4) * 100);
  }
  onlyNumbers(event: any, fieldName: keyof typeof this.formData) {
    const input = event.target;
    input.value = input.value.replace(/[^0-9]/g, '');
    (this.formData as any)[fieldName] = input.value;
  }
  onUniversityChange() {
    this.formData.desiredDiploma = '';
  }

  isLoggedIn(): boolean {
    return this.router.url.startsWith('/student/') && Boolean(this.authService.user());
  }

  validateStep(): boolean {
    const s = this.step();
    const loggedIn = this.isLoggedIn();
    if (s === 1) {
      if (!this.formData.firstName || !this.formData.lastName || !this.formData.email || (!loggedIn && !this.formData.password)) {
        this.error.set('Veuillez remplir tous les champs personnels.');
        return false;
      }
    } else if (s === 2) {
      if (!this.formData.cinPassport || !this.formData.country || !this.formData.birthDate || !this.formData.sex || !this.formData.phone || !this.formData.address) {
        this.error.set('Veuillez remplir toutes les informations personnelles.');
        return false;
      }
    } else if (s === 3) {
      if (!this.formData.lastDiploma || !this.formData.diplomaYear) {
        this.error.set('Veuillez remplir les informations sur votre diplôme obtenu.');
        return false;
      }
    } else if (s === 4) {
      if (!this.formData.university || !this.formData.desiredDiploma || !this.formData.level || !this.formData.courseTime || !this.formData.knownBy) {
        this.error.set('Veuillez remplir toutes les informations.');
        return false;
      }
    }
    return true;
  }

  handleNext() {
    if (this.validateStep()) {
      this.step.update(s => s + 1);
      this.error.set('');
    }
  }

  handleBack() {
    this.step.update(s => s - 1);
    this.error.set('');
  }

  selectCountry(country: string) {
    this.countrySearch = country;   // ⭐ met le pays dans l'input
    this.formData.country = country; // ⭐ sauvegarde le pays sélectionné
    this.showCountryDropdown.set(false); // ferme la liste
  }

  selectSex(sex: string) {
    this.sexSearch = sex;
    this.formData.sex = sex;
    this.showSexDropdown.set(false);
  }

  get filteredLastDiplomaOptions() {
    return this.diplomaOptions.filter(d => d.toLowerCase().includes(this.lastDiplomaSearch.toLowerCase()));
  }

  selectLastDiploma(diploma: string) {
    this.lastDiplomaSearch = diploma;
    this.formData.lastDiploma = diploma;
    this.showLastDiplomaDropdown.set(false);
  }

  get filteredUniversityOptions() {
    return this.universityOptions.filter(u => u.toLowerCase().includes(this.universitySearch.toLowerCase()));
  }

  selectUniversity(uni: string) {
    this.universitySearch = uni;
    this.formData.university = uni;
    this.showUniversityDropdown.set(false);
    this.onUniversityChange(); // Reset desired diploma
    this.desiredDiplomaSearch = ''; // Also reset search field for diploma
  }

  get filteredDesiredDiplomaOptions() {
    if (!this.formData.university) return [];
    const dynamicForUni = this.orientationService.parcoursList().filter(p => p.universite === this.formData.university);
    let all: Array<{ type: 'header' | 'item'; text: string }> = [];
    if (dynamicForUni.length > 0) {
      const grouped = new Map<string, string[]>();
      for (const p of dynamicForUni) {
        const key = p.type || 'Formations';
        const list = grouped.get(key) || [];
        list.push(p.nom);
        grouped.set(key, list);
      }
      grouped.forEach((items, header) => {
        all.push({ type: 'header', text: header });
        items.forEach(text => all.push({ type: 'item', text }));
      });
    } else {
      all = this.diplomasByUniversity[this.formData.university] || [];
    }
    const q = this.desiredDiplomaSearch.toLowerCase();
    if (!q) return all;
    return all.filter(d => d.type === 'item' && d.text.toLowerCase().includes(q));
  }

  selectDesiredDiploma(diploma: string) {
    this.desiredDiplomaSearch = diploma;
    this.formData.desiredDiploma = diploma;
    this.showDesiredDiplomaDropdown.set(false);
  }

  get filteredLevelOptions() {
    return this.levelOptions.filter(l => l.includes(this.levelSearch));
  }

  selectLevel(level: string) {
    this.levelSearch = level;
    this.formData.level = level;
    this.showLevelDropdown.set(false);
  }

  get filteredCourseTimeOptions() {
    return this.courseTimeOptions.filter(c => c.toLowerCase().includes(this.courseTimeSearch.toLowerCase()));
  }

  selectCourseTime(course: string) {
    this.courseTimeSearch = course;
    this.formData.courseTime = course;
    this.showCourseTimeDropdown.set(false);
  }

  get filteredKnownByOptions() {
    return this.knownByOptions.filter(k =>
      k.label.toLowerCase().includes(this.knownBySearch.toLowerCase())
    );
  }

  selectKnownBy(knownBy: string) {
    this.knownBySearch = knownBy;
    this.formData.knownBy = knownBy;
    this.showKnownByDropdown.set(false);
  }

  async handleSubmit(e?: Event) {
    if (e) e.preventDefault();
    const isLoggedIn = this.isLoggedIn();
    if (!this.formData.firstName || !this.formData.lastName || !this.formData.email || (!isLoggedIn && !this.formData.password)) {
      this.error.set('Veuillez renseigner votre Nom, Prénom, Email et Mot de passe.');
      return;
    }

    this.isSubmitting.set(true);
    try {
      const uni: 'IIT' | 'ISB' = this.formData.university === 'ISB' ? 'ISB' : 'IIT';
      const formationId = this.routeFormationId || this.orientationService.resolveFormationId(uni, this.formData.desiredDiploma);

      if (!isLoggedIn) {
        await this.authService.register({
          ...this.formData,
          role: 'student'
        });
      }

      await firstValueFrom(
        this.orientationService.updateMyCandidateProfile({
          nom: this.formData.lastName,
          prenom: this.formData.firstName,
          telephone: this.formData.phone || null,
          CIN: this.formData.cinPassport || null,
          pays: this.formData.country || null,
          dateNaissance: this.formData.birthDate || null,
          sexe: this.formData.sex || null,
          adresse: this.formData.address || null,
          universite: uni,
          dernierDiplomeObtenu: this.formData.lastDiploma || null,
          anneeObtention: this.formData.diplomaYear || null,
          diplomeSouhaite: this.formData.desiredDiploma || null,
          niveau: this.formData.level ? Number(this.formData.level) : null,
          cours: this.formData.courseTime || null,
          sourceConnaissanceUniversite: this.formData.knownBy || null
        })
      );

      await firstValueFrom(this.orientationService.createPreregistrationBackend(formationId, true));
      this.orientationService.loadStudentData();
      this.error.set('');
      this.step.set(5);
    } catch (err: any) {
      this.error.set(err?.message || "Une erreur est survenue lors de l'inscription.");
    } finally {
      this.isSubmitting.set(false);
    }
  }

  goToDashboard() {
    this.router.navigate(['/student/qcm']);
  }
}
