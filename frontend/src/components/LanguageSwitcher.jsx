import { LANGUAGES } from '../i18n/i18n';
import useI18n from '../i18n/useI18n';

// "EN | RO" toggle. The choice is saved in the browser (localStorage) and kept after a refresh.
export default function LanguageSwitcher({ className = '' }) {
    const { lang, setLanguage, t } = useI18n();
    return (
        <div
            role="group"
            aria-label={t('language.label')}
            title={t('language.label')}
            className={`inline-flex items-center gap-0.5 p-0.5 rounded-full border border-outline-variant bg-surface-container-lowest ${className}`}
        >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px] text-on-surface-variant pl-1.5 pr-0.5">language</span>
            {LANGUAGES.map((l) => {
                const on = l.code === lang;
                return (
                    <button
                        key={l.code}
                        type="button"
                        lang={l.code}
                        onClick={() => setLanguage(l.code)}
                        aria-pressed={on}
                        aria-label={l.label}
                        title={l.label}
                        className={`h-7 px-2.5 rounded-full text-label-sm font-label-md transition-colors ${on
                            ? 'bg-primary text-on-primary'
                            : 'text-on-surface-variant hover:bg-surface-variant'
                            }`}
                    >
                        {l.short}
                    </button>
                );
            })}
        </div>
    );
}
