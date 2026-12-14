import { Injectable, signal, computed, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, catchError, map, of, switchMap } from 'rxjs';
import { environment } from '../../environments/environment';
import { OrientationService } from './orientation.service';

/* ─── Types ─────────────────────────────────────────────────────────────── */
export type MessageType = 'normal' | 'question' | 'resume';

export interface MessageSource {
  title: string;
  page?: number | string | null;
}

export interface Message {
  id: string;
  text: string;
  sender: 'user' | 'ai';
  timestamp: Date;
  type?: MessageType;
  source?: string;
  sources?: MessageSource[];
  suggestions?: string[];
}

export interface Conversation {
  id: string;
  title: string;
  date: string;
  isFavorite?: boolean;
  messages: Message[];
}

@Injectable({
  providedIn: 'root'
})
export class ChatbotService {
  private http = inject(HttpClient);
  private orientationService = inject(OrientationService);
  private readonly apiV1 = `${environment.apiUrl}/v1`;
  private readonly VISITOR_TOKEN_KEY = 'smartcampus_visitor_token';
  private favIds = new Set<string>();
  private customTitles: Record<string, string> = {};

  conversations = signal<Conversation[]>([]);
  activeConvId = signal<string | null>(null);
  isTyping = signal<boolean>(false);
  searchQuery = signal<string>('');

  private hasRealUserToken(): boolean {
    const userToken = sessionStorage.getItem('unihelp_token');
    return Boolean(userToken);
  }

  private getToken(): string | null {
    if (this.hasRealUserToken()) {
      return sessionStorage.getItem('unihelp_token');
    }
    return sessionStorage.getItem(this.VISITOR_TOKEN_KEY);
  }

  private getAuthHeaders(tokenOverride?: string | null): HttpHeaders {
    const token = tokenOverride ?? this.getToken();
    if (!token) return new HttpHeaders();
    if (this.hasRealUserToken() && token === sessionStorage.getItem('unihelp_token')) {
      return new HttpHeaders({ Authorization: `Bearer ${token}` });
    }
    return new HttpHeaders({ 'X-Session-Token': token });
  }

  private ensureSessionToken(): Observable<string | null> {
    const existing = this.getToken();
    if (existing) return of(existing);

    return this.http.post<{ session_id: string; session_token: string }>(
      `${this.apiV1}/auth/sessions/anonymous`,
      {}
    ).pipe(
      map(res => {
        if (res?.session_token) {
          sessionStorage.setItem(this.VISITOR_TOKEN_KEY, res.session_token);
          return res.session_token;
        }
        return null;
      }),
      catchError(() => of(null))
    );
  }

  private parseBackendDate(isoDate?: string): Date {
    if (!isoDate) return new Date();
    const hasTz = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(isoDate);
    return new Date(hasTz ? isoDate : `${isoDate}Z`);
  }

  private formatConvDate(isoDate?: string): string {
    if (!isoDate) return "Aujourd'hui";
    const d = new Date(isoDate);
    const today = new Date();
    const yesterday = new Date();
    yesterday.setDate(today.getDate() - 1);
    if (d.toDateString() === today.toDateString()) return "Aujourd'hui";
    if (d.toDateString() === yesterday.toDateString()) return 'Hier';
    return d.toLocaleDateString('fr-FR');
  }

  private readFavIds(): Set<string> {
    return new Set<string>(this.favIds);
  }

  private writeFavIds(ids: Set<string>): void {
    this.favIds = new Set<string>(ids);
  }

  private readCustomTitles(): Record<string, string> {
    return { ...this.customTitles };
  }

  private writeCustomTitles(titles: Record<string, string>): void {
    this.customTitles = { ...titles };
  }

  loadConversations(): void {
    this.ensureSessionToken().pipe(
      switchMap(token => {
        if (!token) return of(null);
        return this.http.get<any[]>(`${this.apiV1}/conversations`, {
          headers: this.getAuthHeaders(token)
        }).pipe(catchError(() => of(null)));
      })
    ).subscribe(items => {
      if (items !== null) {
        const favIds = this.readFavIds();
        const customTitles = this.readCustomTitles();
        const mapped: Conversation[] = items.map(c => {
          const id = String(c.conversation_id);
          return {
            id,
            title: customTitles[id] || c.titre || `Conversation #${c.conversation_id}`,
            date: this.formatConvDate(c.created_at),
            isFavorite: favIds.has(id),
            messages: (c.messages || []).map((m: any) => {
              const sources = this.mapSources(m.sources);
              return {
                id: String(m.id),
                text: m.content,
                sender: m.role === 'user' ? 'user' : 'ai',
                timestamp: this.parseBackendDate(m.created_at),
                type: m.role === 'user' ? undefined : 'question',
                sources,
                source: sources.length
                  ? `Sources vérifiées : ${sources.map(s => s.page != null && s.page !== '' ? `${s.title} (p. ${s.page})` : s.title).join(' | ')}`
                  : undefined
              };
            })
          };
        });
        this.conversations.set(mapped);
      }
    });
  }

  /* ── Computed state ── */
  activeConversation = computed(() =>
    this.conversations().find(c => c.id === this.activeConvId())
  );

  messages = computed(() => this.activeConversation()?.messages || []);

  filteredConversations = computed(() => {
    const q = this.searchQuery().toLowerCase();
    return this.conversations().filter(c => c.title.toLowerCase().includes(q));
  });

  favoriteConversations = computed(() =>
    this.filteredConversations().filter(c => c.isFavorite)
  );

  todayConversations = computed(() =>
    this.filteredConversations().filter(c => c.date === "Aujourd'hui" && !c.isFavorite)
  );

  hierConversations = computed(() =>
    this.filteredConversations().filter(c => c.date === 'Hier' && !c.isFavorite)
  );

  olderConversations = computed(() =>
    this.filteredConversations().filter(
      c => c.date !== "Aujourd'hui" && c.date !== 'Hier' && !c.isFavorite
    )
  );

  showEmptyState = computed(() =>
    !this.activeConvId() && this.messages().length === 0
  );

  /* ── Actions ── */
  startNewConversation() {
    this.activeConvId.set(null);
  }

  setActiveConv(id: string) {
    this.activeConvId.set(id);
    const existing = this.conversations().find(c => c.id === id);
    if (/^\d+$/.test(id) && (!existing || existing.messages.length === 0)) {
      this.http.get<any>(`${this.apiV1}/conversations/${id}`, {
        headers: this.getAuthHeaders()
      }).pipe(catchError(() => of(null))).subscribe(conv => {
        if (conv && conv.messages) {
          const loadedMsgs: Message[] = conv.messages.map((m: any) => {
            const sources = this.mapSources(m.sources);
            return {
              id: String(m.id),
              text: m.content,
              sender: m.role === 'user' ? 'user' : 'ai',
              timestamp: this.parseBackendDate(m.created_at),
              type: m.role === 'user' ? undefined : 'question',
              sources,
              source: sources.length
                ? `Sources vérifiées : ${sources.map(s => s.page != null && s.page !== '' ? `${s.title} (p. ${s.page})` : s.title).join(' | ')}`
                : undefined
            };
          });
          this.conversations.update(list =>
            list.map(c => c.id === id ? { ...c, messages: loadedMsgs } : c)
          );
        }
      });
    }
  }

  deleteConversation(id: string) {
    this.conversations.update(list => list.filter(c => c.id !== id));
    if (this.activeConvId() === id) this.activeConvId.set(null);

    const favIds = this.readFavIds();
    if (favIds.delete(id)) this.writeFavIds(favIds);

    const titles = this.readCustomTitles();
    if (titles[id]) {
      delete titles[id];
      this.writeCustomTitles(titles);
    }

    if (/^\d+$/.test(id)) {
      this.http.delete(`${this.apiV1}/conversations/${id}`, {
        headers: this.getAuthHeaders()
      }).pipe(catchError(() => of(null))).subscribe();
    }
  }

  toggleFavorite(id: string) {
    const favIds = this.readFavIds();
    if (favIds.has(id)) favIds.delete(id);
    else favIds.add(id);
    this.writeFavIds(favIds);

    this.conversations.update(list =>
      list.map(c => c.id === id ? { ...c, isFavorite: !c.isFavorite } : c)
    );
  }

  renameConversation(id: string, newTitle: string) {
    const titles = this.readCustomTitles();
    titles[id] = newTitle;
    this.writeCustomTitles(titles);

    this.conversations.update(list =>
      list.map(c => c.id === id ? { ...c, title: newTitle } : c)
    );
  }

  sendMessage(text: string) {
    if (!text.trim()) return;

    const cleanText = text.trim();
    const userMsg: Message = {
      id: Date.now().toString(),
      text: cleanText,
      sender: 'user',
      timestamp: new Date(),
    };

    let currentConvId = this.activeConvId();
    if (!currentConvId) {
      const tempId = 'temp-' + Date.now();
      const newConv: Conversation = {
        id: tempId,
        title: cleanText.substring(0, 36) + (cleanText.length > 36 ? '...' : ''),
        date: "Aujourd'hui",
        messages: [userMsg],
      };
      this.conversations.update(list => [newConv, ...list]);
      this.activeConvId.set(tempId);
      currentConvId = tempId;
    } else {
      this.addMessageToConv(currentConvId, userMsg);
    }

    this.isTyping.set(true);

    this.askBackend(currentConvId, cleanText, (resolvedConvId, err) => {
      const detail = err?.error?.error?.message || err?.message || 'Backend ou LLM indisponible.';
      this.addMessageToConv(resolvedConvId, {
        id: (Date.now() + 1).toString(),
        text: `Impossible d'obtenir une réponse vérifiée du backend (${detail}).`,
        sender: 'ai',
        timestamp: new Date(),
        type: 'normal',
        source: 'Erreur backend',
      });
      this.isTyping.set(false);
    });
  }

  private askBackend(
    convIdInitial: string,
    cleanText: string,
    onFailure: (resolvedConvId: string, err: any) => void
  ) {
    const convRef = { id: convIdInitial };
    let lastError: any = null;
    const sendWithToken = (tok: string): Observable<any> => {
      const headers = this.getAuthHeaders(tok);
      const ensureConv$ = /^\d+$/.test(convRef.id)
        ? of(Number(convRef.id))
        : this.http.post<any>(`${this.apiV1}/conversations`, {}, { headers }).pipe(
            map(conv => {
              const realId = String(conv.conversation_id);
              this.conversations.update(list =>
                list.map(c => c.id === convRef.id ? { ...c, id: realId } : c)
              );
              if (this.activeConvId() === convRef.id) {
                this.activeConvId.set(realId);
              }
              convRef.id = realId;
              return conv.conversation_id as number;
            })
          );

      return ensureConv$.pipe(
        switchMap(convId =>
          this.http.post<any>(`${this.apiV1}/conversations/${convId}/messages`, { message: cleanText }, { headers })
        )
      );
    };

    this.ensureSessionToken().pipe(
      switchMap(token => token ? sendWithToken(token) : of(null)),
      catchError(err => {
        lastError = err;
        if ((err?.status === 401 || err?.status === 403 || err?.status === 404) && !this.hasRealUserToken()) {
          sessionStorage.removeItem(this.VISITOR_TOKEN_KEY);
          if (!/^\d+$/.test(convRef.id) || err?.status === 401 || err?.status === 403) {
            return this.ensureSessionToken().pipe(
              switchMap(fresh => fresh ? sendWithToken(fresh) : of(null)),
              catchError(retryErr => {
                lastError = retryErr;
                return of(null);
              })
            );
          }
        }
        return of(null);
      })
    ).subscribe(res => {
      if (res && res.response) {
        const sources = this.mapSources(res.sources);
        const modelTag = res.metadata?.model ? ` [${res.metadata.model}]` : '';
        const aiMsg: Message = {
          id: String(res.message_id || Date.now() + 1),
          text: res.response,
          sender: 'ai',
          timestamp: res.created_at ? this.parseBackendDate(res.created_at) : new Date(),
          type: 'question',
          sources,
          source: sources.length
            ? `Sources vérifiées : ${sources.map(s => s.page != null && s.page !== '' ? `${s.title} (p. ${s.page})` : s.title).join(' | ')}${modelTag}`
            : `SmartCampus AI${modelTag}`,
          suggestions: this.buildCandidateFollowUps(cleanText, sources, res),
        };
        this.addMessageToConv(convRef.id, aiMsg);
        this.isTyping.set(false);
      } else {
        onFailure(convRef.id, lastError);
      }
    });
  }

  private mapSources(rawSources: any): MessageSource[] {
    if (!Array.isArray(rawSources)) return [];
    return rawSources
      .filter((s: any) => s && s.title)
      .map((s: any) => ({ title: String(s.title), page: s.page ?? null }));
  }

  private buildCandidateFollowUps(userText: string, sources: MessageSource[], res: any): string[] {
    if (Array.isArray(res?.suggestions) && res.suggestions.length > 0) {
      return res.suggestions.map((s: any) => String(s)).filter(Boolean).slice(0, 3);
    }

    const asked = userText.toLowerCase();
    const candidates: string[] = [];
    const sourceText = sources.map(s => s.title.toLowerCase()).join(' ');
    const formations = this.orientationService.parcoursList();

    for (const f of formations) {
      if (candidates.length >= 2) break;
      const q = `Quels sont les prérequis, débouchés et tarifs pour ${f.nom} (${f.universite}) ?`;
      if (!asked.includes(f.nom.toLowerCase())) {
        candidates.push(q);
      }
    }

    if (sourceText.includes('isb') || asked.includes('isb')) {
      candidates.push(
        "Quelles spécialités peut-on suivre en Licence Nationale en Gestion à l'ISB ?",
        "Quels diplômes et prérequis linguistiques sont exigés pour le MBA de l'ISB ?",
        "Quelles sont les dates limites d'inscription affichées pour les licences et les mastères de l'ISB ?",
      );
    } else if (sourceText.includes('iit') || asked.includes('iit')) {
      candidates.push(
        "Comment se déroule la procédure d'admission pour les cinq filières d'ingénierie à l'IIT ?",
        "Quels sont les frais d'inscription nationaux et internationaux pour le Cycle Ingénieur Génie Informatique à l'IIT ?",
        "Quelles licences permettent d'intégrer le Cycle Ingénieur Génie Informatique à l'IIT selon le règlement officiel ?",
      );
    }

    const fallbacks = [
      "Quelles sont les étapes du parcours d'admission via la plateforme SmartCampus AI et combien de temps dure l'entretien ?",
      "Quelle est la différence entre le Cycle Préparatoire Intégré et la Licence Informatique à l'IIT ?",
      "Quels sont les frais nationaux et internationaux pour les Licences IIT (Génie Logiciel, Big Data, Réseaux & Cybersécurité, IoT vs Mécatronique et Énergies Renouvelables) ?",
      "Quelles spécialités peut-on suivre en Licence Nationale en Gestion à l'ISB ?",
      "Quelles pièces le candidat doit-il apporter lors de l'entretien d'admission en cycle ingénieur à l'IIT ?",
    ];
    for (const fb of fallbacks) {
      if (candidates.length >= 3) break;
      const prefix = fb.toLowerCase().slice(0, 28);
      if (!asked.includes(prefix) && !candidates.includes(fb)) {
        candidates.push(fb);
      }
    }

    return candidates.slice(0, 3);
  }

  submitEdit(msgId: string, text: string) {
    const activeId = this.activeConvId();
    const trimmed = text.trim();
    if (!activeId || !trimmed) return;

    this.conversations.update(list =>
      list.map(c => {
        if (c.id !== activeId) return c;
        const msgIndex = c.messages.findIndex(m => m.id === msgId);
        if (msgIndex === -1) return c;

        const updatedMessage = { ...c.messages[msgIndex], text: trimmed };
        const updatedMessages = [...c.messages.slice(0, msgIndex), updatedMessage];

        return { ...c, messages: updatedMessages };
      })
    );

    this.isTyping.set(true);
    this.askBackend(activeId, trimmed, (resolvedConvId, err) => {
      const detail = err?.error?.error?.message || err?.message || 'Backend ou LLM indisponible.';
      this.addMessageToConv(resolvedConvId, {
        id: Date.now().toString(),
        text: `Impossible de régénérer la réponse (${detail}).`,
        sender: 'ai',
        timestamp: new Date(),
        type: 'normal',
        source: 'Erreur backend',
      });
      this.isTyping.set(false);
    });
  }

  regenerateMessage(msgId: string) {
    const activeId = this.activeConvId();
    if (!activeId) return;

    const conv = this.conversations().find(c => c.id === activeId);
    if (!conv) return;
    const msgIndex = conv.messages.findIndex(m => m.id === msgId);
    if (msgIndex === -1) return;

    let userText = '';
    for (let i = msgIndex - 1; i >= 0; i--) {
      if (conv.messages[i].sender === 'user') {
        userText = conv.messages[i].text;
        break;
      }
    }
    if (!userText) return;

    this.conversations.update(list =>
      list.map(c => c.id === activeId ? { ...c, messages: c.messages.filter(m => m.id !== msgId) } : c)
    );

    this.isTyping.set(true);
    this.askBackend(activeId, userText, (resolvedConvId, err) => {
      const detail = err?.error?.error?.message || err?.message || 'Backend ou LLM indisponible.';
      this.addMessageToConv(resolvedConvId, {
        id: Date.now().toString(),
        text: `Impossible de régénérer la réponse (${detail}).`,
        sender: 'ai',
        timestamp: new Date(),
        type: 'normal',
        source: 'Erreur backend',
      });
      this.isTyping.set(false);
    });
  }

  private addMessageToConv(convId: string, msg: Message) {
    this.conversations.update(list =>
      list.map(c => c.id === convId ? { ...c, messages: [...c.messages, msg] } : c)
    );
  }
}
