import { Injectable, signal, effect, inject } from '@angular/core';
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
  private readonly STORAGE_KEY = 'eduportal_user';
  private readonly TOKEN_KEY = 'unihelp_token';
  private readonly REFRESH_TOKEN_KEY = 'unihelp_refresh_token';
  private readonly authBaseUrl = `${environment.apiUrl}/v1/auth`;

  // Signals for state
  user = signal<User | null>(null);
  isLoading = signal<boolean>(true);

  constructor() {
    const storedUser = localStorage.getItem(this.STORAGE_KEY);
    if (storedUser) {
      try {
        const parsed: User = JSON.parse(storedUser);
        if (parsed.role === 'enseignant' && !parsed.university) {
          parsed.university = 'IIT';
        }
        this.user.set(parsed);
      } catch (e) {
        console.error('Failed to parse stored user', e);
      }
    }
    this.isLoading.set(false);

    effect(() => {
      const currentUser = this.user();
      if (currentUser) {
        localStorage.setItem(this.STORAGE_KEY, JSON.stringify(currentUser));
      } else {
        localStorage.removeItem(this.STORAGE_KEY);
        localStorage.removeItem(this.TOKEN_KEY);
      }
    });
  }

  private mapBackendRole(role: string): Role {
    const r = (role || '').toLowerCase();
    if (r.includes('admin') || r === 'a') return 'admin';
    if (r.includes('enseignant') || r === 'e') return 'enseignant';
    return 'student';
  }

  async login(email: string, password = 'password', fallbackRole: Role = 'student'): Promise<void> {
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

        localStorage.setItem(this.TOKEN_KEY, tokenRes.access_token);
        if (tokenRes.refresh_token) {
          localStorage.setItem(this.REFRESH_TOKEN_KEY, tokenRes.refresh_token);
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
        localStorage.setItem(this.TOKEN_KEY, res.access_token);
        if (res.refresh_token) {
          localStorage.setItem(this.REFRESH_TOKEN_KEY, res.refresh_token);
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
      if (apiError?.status === 0) {
        throw new Error('Impossible de contacter le serveur SmartCampus (http://localhost:8000).');
      }
      const detail =
        apiError?.error?.error?.details?.[0]?.issue ||
        apiError?.error?.error?.message ||
        apiError?.error?.detail ||
        apiError?.message;
      throw new Error(detail || "Erreur lors de l'inscription");
    } finally {
      this.isLoading.set(false);
    }
  }

  logout(): void {
    this.http.post(`${this.authBaseUrl}/logout`, {}).subscribe({ error: () => {} });
    localStorage.removeItem(this.TOKEN_KEY);
    localStorage.removeItem(this.REFRESH_TOKEN_KEY);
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
    const token = localStorage.getItem(this.TOKEN_KEY);
    if (!token || token.startsWith('static-token-')) {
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
    const token = localStorage.getItem(this.TOKEN_KEY);
    if (!token || token.startsWith('static-token-')) {
      return Promise.resolve(null);
    }
    return firstValueFrom(
      this.http.patch<BackendMeResponse>(`${this.authBaseUrl}/me`, payload, {
        headers: new HttpHeaders({ Authorization: `Bearer ${token}` })
      })
    );
  }
}
