import {
  Component,
  signal,
  computed,
  ElementRef,
  ViewChild,
  AfterViewChecked,
  AfterViewInit,
  inject,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { LucideAngularModule } from 'lucide-angular';
import { animate, style, transition, trigger } from '@angular/animations';
import { ChatbotService, Message, MessageType } from '../../../services/chatbot.service';
import { OrientationService } from '../../../services/orientation.service';
import { AuthService } from '../../../services/auth.service';

interface CandidateOption {
  category: string;
  title: string;
  prompt: string;
}

/* ─── Component ──────────────────────────────────────────────────────────── */
@Component({
  selector: 'app-chatbot',
  standalone: true,
  imports: [CommonModule, FormsModule, LucideAngularModule],
  templateUrl: './chatbot.component.html',
  styleUrls: ['./chatbot.component.css'],
  animations: [
    trigger('fadeSlideDown', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translate(-50%, -20px)' }),
        animate('250ms ease-out', style({ opacity: 1, transform: 'translate(-50%, 0)' })),
      ]),
      transition(':leave', [
        animate('200ms ease-in', style({ opacity: 0, transform: 'translate(-50%, -20px)' })),
      ]),
    ]),
    trigger('fadeSlideUp', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(10px)' }),
        animate('200ms ease-out', style({ opacity: 1, transform: 'translateY(0)' })),
      ]),
      transition(':leave', [
        animate('150ms ease-in', style({ opacity: 0, transform: 'translateY(10px)' })),
      ]),
    ]),
    trigger('msgIn', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(40px)' }),
        animate('500ms cubic-bezier(0.34, 1.56, 0.64, 1)', style({ opacity: 1, transform: 'translateY(0)' })),
      ]),
    ]),
    trigger('chipIn', [
      transition(':enter', [
        style({ opacity: 0, transform: 'translateY(4px)' }),
        animate('200ms 200ms ease-out', style({ opacity: 1, transform: 'translateY(0)' })),
      ]),
    ]),
  ],
})
export class ChatbotComponent implements AfterViewChecked, AfterViewInit {
  @ViewChild('scrollContainer') scrollContainer!: ElementRef;
  @ViewChild('textarea') textareaRef!: ElementRef;

  private chatbotService = inject(ChatbotService);
  private orientationService = inject(OrientationService);
  private authService = inject(AuthService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);

  isVisitorMode = signal<boolean>(this.route.snapshot.data['visitorMode'] === true);

  /* ── Local Component UI State ── */
  inputValue = '';
  toast = signal<string | null>(null);
  candidateMe = signal<any | null>(null);
  contextMenuId = signal<string | null>(null);
  renamingId = signal<string | null>(null);
  renamingValue = '';
  /* ── Edit Message State ── */
  editingMessageId = signal<string | null>(null);
  editingText = '';
  @ViewChild('fileInput') fileInput!: ElementRef<HTMLInputElement>;

  /* ── Delegated signals from ChatbotService ── */
  conversations = this.chatbotService.conversations;
  activeConvId = this.chatbotService.activeConvId;
  isTyping = this.chatbotService.isTyping;
  searchQuery = this.chatbotService.searchQuery;

  activeConversation = this.chatbotService.activeConversation;
  messages = this.chatbotService.messages;
  filteredConversations = this.chatbotService.filteredConversations;
  favoriteConversations = this.chatbotService.favoriteConversations;
  todayConversations = this.chatbotService.todayConversations;
  hierConversations = this.chatbotService.hierConversations;
  olderConversations = this.chatbotService.olderConversations;
  showEmptyState = this.chatbotService.showEmptyState;

  /* ── 3 questions clés issues des tests RAG ── */
  candidateOptions = computed<CandidateOption[]>(() => [
    {
      category: 'Admissions & parcours',
      title: 'Étapes d’admission & entretien SmartCampus',
      prompt: "Quelles sont les étapes du parcours d'admission via la plateforme SmartCampus AI et combien de temps dure l'entretien ?",
    },
    {
      category: 'Tarifs & paiement IIT',
      title: 'Frais d’inscription & réduction paiement intégral',
      prompt: "Existe-t-il une réduction en cas de paiement intégral des frais de scolarité à l'IIT, et quelle est la politique de majoration et de remboursement ?",
    },
    {
      category: 'Prérequis & équivalences',
      title: 'Licences éligibles au Cycle Ingénieur IIT',
      prompt: "Quelles licences permettent d'intégrer le Cycle Ingénieur Génie Informatique à l'IIT selon le règlement officiel ?",
    },
  ]);

  /* ── Lifecycle ── */
  private shouldScroll = false;

  ngAfterViewChecked() {
    if (this.shouldScroll) {
      this.scrollToBottom();
      this.shouldScroll = false;
    }
  }

  ngAfterViewInit() {
    this.orientationService.loadFormations();
    if (this.authService.user()?.role === 'student') {
      this.orientationService.getMyCandidateProfile().subscribe(me => {
        if (me) this.candidateMe.set(me);
      });
    }
    this.chatbotService.loadConversations();
    const keepSession = this.route.snapshot.queryParamMap.get('keepSession') === '1';
    if (this.isVisitorMode() && !keepSession) {
      this.chatbotService.startNewConversation();
    }
    const prompt = this.route.snapshot.queryParamMap.get('prompt');
    if (prompt) {
      setTimeout(() => this.sendMessage(prompt), 100);
    }
  }

  goHome() {
    this.router.navigate(['/']);
  }

  goToLogin() {
    this.router.navigate(['/login']);
  }

  /* ── Scroll ── */
  scrollToBottom() {
    if (this.scrollContainer) {
      const el = this.scrollContainer.nativeElement;
      el.scrollTop = el.scrollHeight;
    }
  }

  /* ── Textarea ── */
  adjustHeight() {
    if (this.textareaRef) {
      const el = this.textareaRef.nativeElement;
      el.style.height = 'auto';
      el.style.height = Math.min(el.scrollHeight, 150) + 'px';
    }
  }

  handleEnter(e: Event) {
    const ev = e as KeyboardEvent;
    if (ev.key === 'Enter' && !ev.shiftKey) {
      ev.preventDefault();
      this.handleSend();
    }
  }

  handleSend() {
    if (!this.inputValue.trim() || this.isTyping()) return;
    this.sendMessage(this.inputValue.trim());
    this.inputValue = '';
    setTimeout(() => this.adjustHeight(), 0);
  }

  /* ── Send message ── */
  sendMessage(text: string) {
    if (!text.trim()) return;
    this.chatbotService.sendMessage(text);
    this.shouldScroll = true;
  }

  getOptionIcon(category: string): string {
    const c = (category || '').toLowerCase();
    if (c.includes('profil') || c.includes('projet')) return 'sparkles';
    if (c.includes('programme') || c.includes('formation')) return 'graduation-cap';
    if (c.includes('tarif')) return 'coins';
    return 'help-circle';
  }

  /**
   * Handles suggestion chip clicks. If the suggestion is to summarize a document,
   * opens the hidden file selector, otherwise forwards as a normal message.
   */
  handleSuggestion(suggestion: string) {
    const lowered = suggestion.toLowerCase();
    if (lowered.includes('résumer') && lowered.includes('document')) {
      this.fileInput.nativeElement.value = '';
      this.fileInput.nativeElement.click();
    } else {
      this.sendMessage(suggestion);
    }
  }

  /**
   * Reads the selected file and sends only its name as a chat message.
   */
  onFileSelected(event: Event) {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files.length > 0) {
      const file = input.files[0];
      const msg = `Document sélectionné : ${file.name}`;
      this.sendMessage(msg);
    }
  }

  /* ── Conversation management ── */
  startNewConversation() {
    this.chatbotService.startNewConversation();
    this.inputValue = '';
    this.cancelEdit();
  }

  setActiveConv(id: string) {
    this.chatbotService.setActiveConv(id);
    this.shouldScroll = true;
    this.cancelEdit();
  }

  isDeleteModalOpen = signal(false);
  deletingConvId = signal<string | null>(null);

  deleteConversation(id: string) {
    this.deletingConvId.set(id);
    this.isDeleteModalOpen.set(true);
    this.contextMenuId.set(null);
  }

  confirmDelete() {
    const id = this.deletingConvId();
    if (id) {
      this.chatbotService.deleteConversation(id);
      this.showToast('Conversation supprimée');
      this.cancelEdit();
    }
    this.isDeleteModalOpen.set(false);
    this.deletingConvId.set(null);
  }

  cancelDelete() {
    this.isDeleteModalOpen.set(false);
    this.deletingConvId.set(null);
  }

  toggleFavorite(id: string) {
    this.chatbotService.toggleFavorite(id);
    this.contextMenuId.set(null);
    this.showToast('Favoris mis à jour');
  }

  /* ── Rename ── */
  startRenaming(convId: string, currentTitle: string) {
    this.contextMenuId.set(null);
    this.renamingId.set(convId);
    this.renamingValue = currentTitle;
  }

  finishRenaming() {
    const id = this.renamingId();
    if (id && this.renamingValue.trim()) {
      this.chatbotService.renameConversation(id, this.renamingValue.trim());
      this.showToast('Conversation renommée');
    }
    this.renamingId.set(null);
    this.renamingValue = '';
  }

  handleRenameKey(e: KeyboardEvent) {
    if (e.key === 'Enter') { e.preventDefault(); this.finishRenaming(); }
    if (e.key === 'Escape') { this.renamingId.set(null); this.renamingValue = ''; }
  }

  /* ── Context menu ── */
  toggleContextMenu(id: string, e: Event) {
    e.stopPropagation();
    this.contextMenuId.set(this.contextMenuId() === id ? null : id);
  }

  closeContextMenu() { this.contextMenuId.set(null); }

  copyMessage(text: string) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => {
        this.showToast('Copié !');
      }).catch(err => {
        this.fallbackCopyText(text);
      });
    } else {
      this.fallbackCopyText(text);
    }
  }

  fallbackCopyText(text: string) {
    const textArea = document.createElement("textarea");
    textArea.value = text;
    textArea.style.top = "0";
    textArea.style.left = "0";
    textArea.style.position = "fixed";
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    try {
      document.execCommand('copy');
      this.showToast('Copié !');
    } catch (err) {
      console.error('Fallback copy failed', err);
      this.showToast('Erreur lors de la copie');
    }
    document.body.removeChild(textArea);
  }

  /* ── Audio / Synthèse vocale & Enregistrement Messenger style ── */
  isSpeaking = signal<boolean>(false);
  isRecording = signal<boolean>(false);
  recordingDuration = signal<number>(0);
  recordingTranscript = '';
  private recordingInterval: any = null;
  private speechRecognitionInstance: any = null;

  formatDuration(seconds: number): string {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
  }

  startRecording() {
    this.isRecording.set(true);
    this.recordingDuration.set(0);
    this.recordingTranscript = '';

    // Chronomètre live
    this.recordingInterval = setInterval(() => {
      this.recordingDuration.update(d => d + 1);
    }, 1000);

    // Reconnaissance vocale continue
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      try {
        const recognition = new SpeechRecognition();
        recognition.lang = 'fr-FR';
        recognition.continuous = true;
        recognition.interimResults = true;

        recognition.onresult = (event: any) => {
          let text = '';
          for (let i = 0; i < event.results.length; i++) {
            text += event.results[i][0].transcript + ' ';
          }
          this.recordingTranscript = text.trim();
        };

        recognition.onerror = () => {};
        recognition.start();
        this.speechRecognitionInstance = recognition;
      } catch (err) {
        console.warn('Microphone error', err);
      }
    }

    this.showToast('Enregistrement audio en cours...');
  }

  cancelRecording() {
    this.stopRecordingTimer();
    this.isRecording.set(false);
    this.recordingDuration.set(0);
    this.recordingTranscript = '';
    this.showToast('Enregistrement vocal annulé');
  }

  sendRecordedAudio() {
    const duration = this.recordingDuration();
    const formatted = this.formatDuration(duration);
    this.stopRecordingTimer();
    this.isRecording.set(false);

    const transcript = this.recordingTranscript.trim();
    const messageToSend = transcript 
      ? `🎤 Message vocal (${formatted}) : "${transcript}"`
      : `🎤 Message vocal (${formatted}) : Demande d'information sur les filières et l'orientation SmartCampus.`;

    this.sendMessage(messageToSend);
    this.recordingDuration.set(0);
    this.recordingTranscript = '';
    this.showToast('Message vocal envoyé !');
  }

  private stopRecordingTimer() {
    if (this.recordingInterval) {
      clearInterval(this.recordingInterval);
      this.recordingInterval = null;
    }
    if (this.speechRecognitionInstance) {
      try {
        this.speechRecognitionInstance.stop();
      } catch {}
      this.speechRecognitionInstance = null;
    }
  }

  readAloud(text?: string) {
    const textToRead = text || (this.messages().length > 0 ? this.messages()[this.messages().length - 1].text : '');
    if (!textToRead) return;

    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(textToRead);
      utterance.lang = 'fr-FR';
      utterance.rate = 1.0;
      utterance.onstart = () => this.isSpeaking.set(true);
      utterance.onend = () => this.isSpeaking.set(false);
      utterance.onerror = () => this.isSpeaking.set(false);
      window.speechSynthesis.speak(utterance);
      this.showToast('Lecture audio en cours...');
    } else {
      this.showToast('Synthèse vocale non supportée par votre navigateur.');
    }
  }

  stopAudio() {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      this.isSpeaking.set(false);
    }
  }

  refreshMessage(msgId: string) {
    this.chatbotService.regenerateMessage(msgId);
    this.showToast("Régénération du message...");
  }

  /* ── Edit Message actions ── */
  editMessage(msg: Message) {
    this.editingMessageId.set(msg.id);
    this.editingText = msg.text;
  }

  cancelEdit() {
    this.editingMessageId.set(null);
    this.editingText = '';
  }

  submitEdit(msgId: string) {
    if (!this.editingText.trim()) return;
    this.chatbotService.submitEdit(msgId, this.editingText);
    this.cancelEdit();
    this.shouldScroll = true;
  }

  showToast(msg: string) {
    this.toast.set(msg);
    setTimeout(() => this.toast.set(null), 2500);
  }

  formatTime(date: Date | any): string {
    const d = date instanceof Date ? date : new Date(date);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  getTypeBadgeClass(type: MessageType | undefined): string {
    if (type === 'question') return 'bg-emerald-100 text-emerald-700';
    return 'bg-purple-100 text-purple-700';
  }

  getTypeBadgeLabel(type: MessageType | undefined): string {
    if (type === 'question') return 'Question & réponse vérifiée';
    return 'Réponse SmartCampus';
  }

  /* Track-by helpers */
  trackById(_: number, item: { id: string }) { return item.id; }
  trackByIdx(i: number) { return i; }
}
