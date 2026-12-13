import { Injectable, signal, effect, computed } from '@angular/core';

const TRANSLATIONS: Record<string, Record<string, string>> = {
  fr: {
    title: 'Paramètres',
    adminTitle: 'Paramètres Admin',
    subtitle: 'Personnalisez votre expérience sur SmartCampus.',
    langTitle: 'Langue',
    langSubtitle: "Choisissez la langue de l'interface",
    displayTitle: "Mode d'affichage",
    displaySubtitle: "Choisissez le thème de l'application",
    darkMode: 'Mode sombre',
    lightMode: 'Mode clair',
    darkDesc: 'Interface avec fond sombre',
    lightDesc: 'Interface avec fond clair',
    aboutTitle: 'À propos',
    aboutSubtitle: "Informations sur l'application et mentions légales"
  },
  en: {
    title: 'Settings',
    adminTitle: 'Admin Settings',
    subtitle: 'Customize your SmartCampus experience.',
    langTitle: 'Language',
    langSubtitle: 'Choose the interface language',
    displayTitle: 'Display Mode',
    displaySubtitle: 'Choose the application theme',
    darkMode: 'Dark mode',
    lightMode: 'Light mode',
    darkDesc: 'Interface with dark background',
    lightDesc: 'Interface with light background',
    aboutTitle: 'About',
    aboutSubtitle: 'Application information and legal notices'
  },
  ar: {
    title: 'الإعدادات',
    adminTitle: 'إعدادات المسؤول',
    subtitle: 'خصّص تجربتك على منصة SmartCampus.',
    langTitle: 'اللغة',
    langSubtitle: 'اختر لغة الواجهة',
    displayTitle: 'وضع العرض',
    displaySubtitle: 'اختر مظهر التطبيق',
    darkMode: 'الوضع الداكن',
    lightMode: 'الوضع الفاتح',
    darkDesc: 'واجهة بخلفية داكنة',
    lightDesc: 'واجهة بخلفية فاتحة',
    aboutTitle: 'حول التطبيق',
    aboutSubtitle: 'معلومات حول التطبيق والإشعارات القانونية'
  }
};

@Injectable({
  providedIn: 'root'
})
export class SettingsService {
  private readonly LANG_KEY = 'smartcampus_lang';
  private readonly DARK_KEY = 'smartcampus_dark_mode';

  selectedLang = signal<string>(localStorage.getItem(this.LANG_KEY) || 'fr');
  isDarkMode = signal<boolean>(localStorage.getItem(this.DARK_KEY) === 'true');
  t = computed(() => TRANSLATIONS[this.selectedLang()] || TRANSLATIONS['fr']);

  constructor() {
    this.applySettings(this.selectedLang(), this.isDarkMode());

    effect(() => {
      const lang = this.selectedLang();
      const dark = this.isDarkMode();
      localStorage.setItem(this.LANG_KEY, lang);
      localStorage.setItem(this.DARK_KEY, String(dark));
      this.applySettings(lang, dark);
    });
  }

  private applySettings(lang: string, dark: boolean): void {
    const html = document.documentElement;
    html.lang = lang;
    html.dir = lang === 'ar' ? 'rtl' : 'ltr';
    html.classList.toggle('dark', dark);
  }

  setLanguage(lang: string): void {
    this.selectedLang.set(lang);
  }

  toggleDarkMode(): void {
    this.isDarkMode.update(v => !v);
  }
}
