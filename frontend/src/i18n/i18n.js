import { createContext } from 'react';
import { TRANSLATIONS } from './translations';

// Languages offered in the switcher. To add one, add its texts in translations.js and a line here.
export const LANGUAGES = [
    { code: 'en', label: 'English', short: 'EN', locale: 'en-GB' },
    { code: 'ro', label: 'Română', short: 'RO', locale: 'ro-RO' },
];

const STORAGE_KEY = 'language';
const isSupported = (code) => LANGUAGES.some((l) => l.code === code);

// Saved choice first, then the browser's language, then English
export function detectLanguage() {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (isSupported(saved)) return saved;
    const browser = (navigator.languages ?? [navigator.language]).map((l) => String(l).slice(0, 2).toLowerCase());
    return browser.find(isSupported) ?? 'en';
}

// The current language, also readable outside React (e.g. by the API client)
let current = detectLanguage();

export function getLanguage() {
    return current;
}

export function setLanguage(code) {
    if (!isSupported(code)) return;
    current = code;
    localStorage.setItem(STORAGE_KEY, code);
    document.documentElement.lang = code;
}
document.documentElement.lang = current;

export const localeOf = (code) => LANGUAGES.find((l) => l.code === code)?.locale ?? 'en-GB';

// t('pantry.expiresInDays', { days: 3 }). With a `count` value, picks the plural form
// (key_one / key_few / key_other) the language needs. Unknown keys fall back to English, then to the key.
export function translate(code, key, vars = {}) {
    let fullKey = key;
    if (typeof vars.count === 'number') {
        const form = new Intl.PluralRules(localeOf(code)).select(vars.count);
        const candidates = [`${key}_${form}`, `${key}_other`];
        fullKey = candidates.find((k) => k in TRANSLATIONS[code] || k in TRANSLATIONS.en) ?? key;
    }
    const text = TRANSLATIONS[code]?.[fullKey] ?? TRANSLATIONS.en[fullKey] ?? key;
    return text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? String(vars[name]) : match));
}

// Same as translate, with the current language. For code outside components.
export const t = (key, vars) => translate(current, key, vars);

// Translates a known English message from the backend, or returns it unchanged
export function translateApiMessage(message) {
    return TRANSLATIONS[current]?.[`api.${message}`] ?? message;
}

export const I18nContext = createContext(null);
