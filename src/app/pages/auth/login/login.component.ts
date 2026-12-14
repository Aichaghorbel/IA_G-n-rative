import { Component, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterModule } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { LucideAngularModule, Mail, Lock, Loader2 } from 'lucide-angular';
import { UniHelpLogoComponent } from '../../../components/uni-help-logo/uni-help-logo.component';
import { AuthService } from '../../../services/auth.service';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, RouterModule, FormsModule, LucideAngularModule, UniHelpLogoComponent],
  templateUrl: './login.component.html'
})
export class LoginComponent {
  email = '';
  password = '';
  error = signal<string>('');
  isSubmitting = signal<boolean>(false);
  showPassword = signal<boolean>(false);

  constructor(private authService: AuthService, private router: Router) {}

  async handleSubmit(e?: Event) {
    if (e) e.preventDefault();
    this.error.set('');

    if (!this.email || !this.password) {
      this.error.set('Veuillez remplir tous les champs.');
      return;
    }

    this.isSubmitting.set(true);
    try {
      await this.authService.login(this.email, this.password);
      const role = this.authService.user()?.role;
      if (!role) {
        throw new Error('Rôle utilisateur introuvable depuis le serveur.');
      }

      if (role === 'student') {
        this.router.navigate(['/student/dashboard']);
      } else if (role === 'enseignant') {
        this.router.navigate(['/enseignant/dashboard']);
      } else {
        this.router.navigate(['/admin/dashboard']);
      }
    } catch (err: any) {
      this.error.set(err?.message || 'Email ou mot de passe incorrect.');
    } finally {
      this.isSubmitting.set(false);
    }
  }
}
