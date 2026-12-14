import { Injectable, signal, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../environments/environment';

export type Role = 'student' | 'admin' | 'enseignant';

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  avatar?: string;
  university?: string;
  field?: string;
}

interface BackendTokenResponse {
  access_token: string;
  token_type: string;
  expires_in?: number;
  refresh_token?: string;
  role: string;
  user_id: number;
}

export interface BackendMeResponse {
  id: number;
  email: string;
  role: string;
  nom: string;
  prenom: string;
  telephone?: string | null;
  departement?: string | null;
  gradAcademique?: string | null;
  specialite?: string | null;
  universite?: string | null;
  permissions: string[];
}

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private http = inject(HttpClient);
  private readonly TOKEN_KEY = 'unihelp_token';
  private readonly REFRESH_TOKEN_KEY = 'unihelp_refresh_token';
  private readonly authBaseUrl = `${environment.apiUrl}/v1/auth`;
  private initPromise: Promise<User | null> | null = null;

  // Signals for state
  user = signal<User | null>(null);
  isLoading = signal<boolean>(true);

  constructor() {
    void this.ensureAuthenticated().finally(() => this.isLoading.set(false));
  }

  getToken(): string | null {
    return sessionStorage.getItem(this.TOKEN_KEY);
  }

  async ensureAuthenticated(): Promise<User | null> {
    const existing = this.user();
    if (existing) {
      return existing;
    }

    const token = sessionStorage.getItem(this.TOKEN_KEY);
    if (!token || token.startsWith('static-token-')) {
      sessionStorage.removeItem(this.TOKEN_KEY);
      sessionStorage.removeItem(this.REFRESH_TOKEN_KEY);
      return null;
    }

    if (!this.initPromise) {
      this.initPromise = this.getMyProfile()
        .then(me => {
          if (!me) {
            sessionStorage.removeItem(this.TOKEN_KEY);
            sessionStorage.removeItem(this.REFRESH_TOKEN_KEY);
            this.user.set(null);
            return null;
          }
          const mappedUser: User = {
            id: String(me.id),
            name: `${me.prenom} ${me.nom}`.trim() || me.email,
            email: me.email,
            role: this.mapBackendRole(me.role),
            field: me.departement || me.specialite || undefined,
            university: me.universite === 'ISB' ? 'ISB' : (me.universite === 'IIT' ? 'IIT' : (me.email.toLowerCase().includes('isb') ? 'ISB' : 'IIT'))
          };
          this.user.set(mappedUser);
          return mappedUser;
        })
        .catch(() => {
          sessionStorage.removeItem(this.TOKEN_KEY);
          sessionStorage.removeItem(this.REFRESH_TOKEN_KEY);
          this.user.set(null);
          return null;
        })
        .finally(() => {
          this.initPromise = null;
        });
    }

    return this.initPromise;
  }

  private mapBackendRole(role: string): Role {
    const r = (role || '').toLowerCase();
    if (r.includes('admin') || r === 'a') return 'admin';
    if (r.includes('enseignant') || r === 'e') return 'enseignant';
    return 'student';
  }

  async login(email: string, password = 'password'): Promise<void> {
    this.isLoading.set(true);

    try {
      const normalizedEmail = email.trim().toLowerCase();

      // 1. Authentification réelle via le backend SmartCampus (/api/v1/auth/login)
      try {
        const tokenRes = await firstValueFrom(
          this.http.post<BackendTokenResponse>(`${this.authBaseUrl}/login`, {
            email: normalizedEmail,
            password
          })
        );

        sessionStorage.setItem(this.TOKEN_KEY, tokenRes.access_token);
        if (tokenRes.refresh_token) {
          sessionStorage.setItem(this.REFRESH_TOKEN_KEY, tokenRes.refresh_token);
        }

        const detectedUni = normalizedEmail.includes('isb') ? 'ISB' : 'IIT';
        let mappedUser: User = {
          id: String(tokenRes.user_id),
          name: normalizedEmail.split('@')[0],
          email: normalizedEmail,
          role: this.mapBackendRole(tokenRes.role),
          university: detectedUni
        };

        try {
          const me = await firstValueFrom(
            this.http.get<BackendMeResponse>(`${this.authBaseUrl}/me`, {
              headers: new HttpHeaders({ Authorization: `Bearer ${tokenRes.access_token}` })
            })
          );
          mappedUser = {
            id: String(me.id),
            name: `${me.prenom} ${me.nom}`.trim() || me.email,
            email: me.email,
            role: this.mapBackendRole(me.role),
            field: me.departement || me.specialite || undefined,
            university: me.universite === 'ISB' ? 'ISB' : (me.universite === 'IIT' ? 'IIT' : (me.email.toLowerCase().includes('isb') ? 'ISB' : 'IIT'))
          };
        } catch {
          // Si /me échoue, on garde les infos issues du token
        }

        this.user.set(mappedUser);
      } catch (apiError: any) {
        if (apiError?.status === 0) {
          throw new Error('Impossible de contacter le serveur SmartCampus.');
        }
        const detail =
          apiError?.error?.error?.message ||
          apiError?.error?.detail ||
          apiError?.error?.message;
        throw new Error(detail || 'Email ou mot de passe incorrect.');
      }
    } catch (err: any) {
      throw new Error(err?.message || 'Identifiants incorrects');
    } finally {
      this.isLoading.set(false);
    }
  }

  private extractApiErrorMessage(apiError: any, fallback: string): string {
    if (apiError?.status === 0) {
      return 'Impossible de contacter le serveur SmartCampus (http://localhost:8000).';
    }
    const firstDetail = apiError?.error?.error?.details?.[0];
    if (firstDetail?.field && firstDetail?.issue) {
      return `${firstDetail.field} : ${firstDetail.issue}`;
    }
    if (firstDetail?.issue) {
      return firstDetail.issue;
    }
    return (
      apiError?.error?.error?.message ||
      apiError?.error?.detail ||
      apiError?.message ||
      fallback
    );
  }

  async register(data: any): Promise<void> {
    this.isLoading.set(true);

    const isTeacher = data.role === 'enseignant';
    const normalizedEmail = (data.email || '').trim().toLowerCase();
    const nom = data.nom || data.lastName || data.name || 'Utilisateur';
    const prenom = data.prenom || data.firstName || '';

    const payload = {
      email: normalizedEmail,
      password: data.password,
      nom,
      prenom,
      role: isTeacher ? 'Enseignant' : 'Candidat',
      telephone: data.phone || data.telephone || null,
      universite: data.university || data.universite || 'IIT',
      departement: data.department || data.departement || null,
      gradAcademique: data.grade || data.gradAcademique || null,
      specialite: data.specialite || data.field || null,
      cin: data.cinPassport || data.cin || null,
      pays: data.country || data.pays || null,
      dateNaissance: data.birthDate || null,
      sexe: data.sex || null,
      adresse: data.address || null,
      dernierDiplomeObtenu: data.lastDiploma || null,
      anneeObtention: data.diplomaYear || null,
      diplomeSouhaite: data.desiredDiploma || null,
      niveau: data.level ? Number(data.level) : null,
      cours: data.courseTime || null,
      sourceConnaissanceUniversite: data.knownBy || null
    };

    try {
      const res = await firstValueFrom(
        this.http.post<BackendTokenResponse>(`${this.authBaseUrl}/register`, payload)
      );

      if (res && res.access_token) {
        sessionStorage.setItem(this.TOKEN_KEY, res.access_token);
        if (res.refresh_token) {
          sessionStorage.setItem(this.REFRESH_TOKEN_KEY, res.refresh_token);
        }
        const newUser: User = {
          id: String(res.user_id),
          name: `${prenom} ${nom}`.trim() || normalizedEmail,
          email: normalizedEmail,
          role: this.mapBackendRole(res.role),
          university: data.university || 'IIT',
          field: data.field || data.desiredDiploma || 'Informatique'
        };
        this.user.set(newUser);
      }
    } catch (apiError: any) {
      throw new Error(this.extractApiErrorMessage(apiError, "Erreur lors de l'inscription"));
    } finally {
      this.isLoading.set(false);
    }
  }

  logout(): void {
    this.http.post(`${this.authBaseUrl}/logout`, {}).subscribe({ error: () => {} });
    sessionStorage.removeItem(this.TOKEN_KEY);
    sessionStorage.removeItem(this.REFRESH_TOKEN_KEY);
    this.initPromise = null;
    this.user.set(null);
  }

  updateAvatar(avatarUrl: string): void {
    this.user.update(u => {
      if (u) {
        return { ...u, avatar: avatarUrl };
      }
      return u;
    });
  }

  getMyProfile() {
    const token = sessionStorage.getItem(this.TOKEN_KEY);
    if (!token) {
      return Promise.resolve(null);
    }
    return firstValueFrom(
      this.http.get<BackendMeResponse>(`${this.authBaseUrl}/me`, {
        headers: new HttpHeaders({ Authorization: `Bearer ${token}` })
      })
    ).catch(() => null);
  }

  updateMyProfile(payload: {
    nom?: string;
    prenom?: string;
    telephone?: string;
    departement?: string;
    gradAcademique?: string;
    specialite?: string;
    universite?: string;
  }) {
    const token = sessionStorage.getItem(this.TOKEN_KEY);
    if (!token) {
      return Promise.resolve(null);
    }
    return firstValueFrom(
      this.http.patch<BackendMeResponse>(`${this.authBaseUrl}/me`, payload, {
        headers: new HttpHeaders({ Authorization: `Bearer ${token}` })
      })
    );
  }
}
