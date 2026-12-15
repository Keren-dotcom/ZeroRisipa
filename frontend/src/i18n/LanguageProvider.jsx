import { useCallback, useMemo, useState } from 'react';
import { I18nContext, getLanguage, localeOf, setLanguage, translate } from './i18n';

// Wrap the app with this so every component can use useI18n()
export default function LanguageProvider({ children }) {
    const [lang, setLang] = useState(getLanguage);

    const changeLanguage = useCallback((code) => {
        setLanguage(code);
        setLang(getLanguage());
    }, []);

    const value = useMemo(() => ({
        lang,
        locale: localeOf(lang),
        setLanguage: changeLanguage,
        t: (key, vars) => translate(lang, key, vars),
        // Unit shown to the user ("pcs" -> "buc"); the saved value does not change
        unitLabel: (unit) => (unit ? translate(lang, `unit.${unit}`).replace(/^unit\./, '') : ''),
    }), [lang, changeLanguage]);

    return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}
