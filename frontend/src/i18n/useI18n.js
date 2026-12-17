import { useContext } from 'react';
import { I18nContext } from './i18n';

// const { t, lang, setLanguage, locale, unitLabel } = useI18n();
export default function useI18n() {
    const context = useContext(I18nContext);
    if (!context) throw new Error('useI18n must be used inside <LanguageProvider>');
    return context;
}
