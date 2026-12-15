import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getErrorMessage } from '../api/axiosClient';
import { deleteHistoryEntry, getCookingHistory } from '../api/history';
import NavBar from './NavBar';
import useI18n from '../i18n/useI18n';

const dayKey = (iso) => new Date(iso).toDateString();

// "Today", "Yesterday", or a full date like "Thursday, 3 December 2026" ("joi, 3 decembrie 2026" in Romanian)
const dayLabel = (iso, t, locale) => {
    const date = new Date(iso);
    const today = new Date();
    const yesterday = new Date();
    yesterday.setDate(today.getDate() - 1);
    if (date.toDateString() === today.toDateString()) return t('history.today');
    if (date.toDateString() === yesterday.toDateString()) return t('history.yesterday');
    return date.toLocaleDateString(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
};

const timeLabel = (iso, locale) => new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });

// Groups the entries (already newest first) by day, keeping the order
const groupByDay = (entries, t, locale) => {
    const groups = [];
    for (const entry of entries) {
        const last = groups[groups.length - 1];
        if (last && last.key === dayKey(entry.cooked_at)) last.entries.push(entry);
        else groups.push({ key: dayKey(entry.cooked_at), label: dayLabel(entry.cooked_at, t, locale), entries: [entry] });
    }
    return groups;
};

export default function CookingHistory() {
    const { t, locale } = useI18n();
    const [entries, setEntries] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [busyId, setBusyId] = useState(null);
    const [error, setError] = useState('');

    useEffect(() => {
        let cancelled = false;
        getCookingHistory()
            .then((data) => { if (!cancelled) setEntries(data); })
            .catch((err) => { if (!cancelled) setError(getErrorMessage(err, t('history.loadFailed'))); })
            .finally(() => { if (!cancelled) setIsLoading(false); });
        return () => { cancelled = true; };
    }, [t]);

    const removeEntry = async (entryId) => {
        setBusyId(entryId);
        try {
            await deleteHistoryEntry(entryId);
            setEntries((prev) => prev.filter((e) => e.id !== entryId));
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, t('history.removeFailed')));
        } finally {
            setBusyId(null);
        }
    };

    const distinctRecipes = new Set(entries.map((e) => e.recipe.id)).size;

    return (
        <div className="min-h-screen bg-surface-container-lowest text-on-surface font-body-md">
            <NavBar />

            <main className="max-w-3xl mx-auto px-gutter-sm md:px-gutter pb-margin">
                <header className="py-space-xl">
                    <h1 className="font-headline-xl text-headline-xl text-on-surface mb-space-sm">{t('history.title')}</h1>
                    <p className="max-w-lg text-on-surface-variant">
                        {t('history.subtitle')}
                    </p>
                    {entries.length > 0 && (
                        <div className="flex flex-wrap gap-space-sm mt-space-md">
                            <span className="px-space-md py-1 rounded-full bg-primary text-on-primary text-label-sm">
                                {t('history.meals', { count: entries.length })}
                            </span>
                            <span className="px-space-md py-1 rounded-full border border-outline-variant text-label-sm">
                                {t('history.recipes', { count: distinctRecipes })}
                            </span>
                        </div>
                    )}
                </header>

                {error && (
                    <div className="p-space-md mb-space-md bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>
                )}

                {isLoading && <p className="text-outline">{t('history.loading')}</p>}

                {!isLoading && entries.length === 0 && !error && (
                    <div className="flex flex-col justify-center items-center gap-space-sm h-48 bg-surface-container-low rounded-xl border border-dashed border-outline-variant text-on-surface-variant text-center px-space-md">
                        <span>{t('history.empty')}</span>
                        <Link to="/recipes" className="text-primary font-label-md hover:underline">{t('history.findSomething')}</Link>
                    </div>
                )}

                {groupByDay(entries, t, locale).map((group) => (
                    <section key={group.key} className="mb-space-lg">
                        <h2 className="font-label-md text-label-md text-on-surface-variant uppercase tracking-wide mb-space-sm">
                            {group.label}
                        </h2>
                        <ul className="flex flex-col gap-space-sm">
                            {group.entries.map((entry) => (
                                <li
                                    key={entry.id}
                                    className="flex items-center gap-space-md p-space-md rounded-xl border border-outline-variant bg-surface-container-lowest"
                                >
                                    <span className="material-symbols-outlined text-primary">skillet</span>
                                    <div className="flex-1 min-w-0">
                                        <Link to={`/recipes/${entry.recipe.id}`} className="font-headline-sm text-on-surface hover:text-primary truncate block">
                                            {entry.recipe.name}
                                        </Link>
                                        <p className="text-label-sm text-on-surface-variant">
                                            {timeLabel(entry.cooked_at, locale)} · {t('history.servings', { count: entry.servings })}
                                        </p>
                                    </div>
                                    <button
                                        type="button"
                                        onClick={() => removeEntry(entry.id)}
                                        disabled={busyId === entry.id}
                                        aria-label={t('history.remove')}
                                        title={t('history.remove')}
                                        className="w-8 h-8 grid place-items-center rounded-full text-on-surface-variant hover:bg-surface-variant transition-colors disabled:opacity-60"
                                    >
                                        <span className="material-symbols-outlined text-[20px]">delete</span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    </section>
                ))}
            </main>
        </div>
    );
}
