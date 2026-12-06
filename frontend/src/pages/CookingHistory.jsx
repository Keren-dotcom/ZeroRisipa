import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getErrorMessage } from '../api/axiosClient';
import { deleteHistoryEntry, getCookingHistory } from '../api/history';
import NavBar from './NavBar';

const dayKey = (iso) => new Date(iso).toDateString();

// "Today", "Yesterday", or a full date like "Thursday, 3 December 2026"
const dayLabel = (iso) => {
    const date = new Date(iso);
    const today = new Date();
    const yesterday = new Date();
    yesterday.setDate(today.getDate() - 1);
    if (date.toDateString() === today.toDateString()) return 'Today';
    if (date.toDateString() === yesterday.toDateString()) return 'Yesterday';
    return date.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
};

const timeLabel = (iso) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });

// Groups the entries (already newest first) by day, keeping the order
const groupByDay = (entries) => {
    const groups = [];
    for (const entry of entries) {
        const last = groups[groups.length - 1];
        if (last && last.key === dayKey(entry.cooked_at)) last.entries.push(entry);
        else groups.push({ key: dayKey(entry.cooked_at), label: dayLabel(entry.cooked_at), entries: [entry] });
    }
    return groups;
};

export default function CookingHistory() {
    const [entries, setEntries] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [busyId, setBusyId] = useState(null);
    const [error, setError] = useState('');

    useEffect(() => {
        let cancelled = false;
        getCookingHistory()
            .then((data) => { if (!cancelled) setEntries(data); })
            .catch((err) => { if (!cancelled) setError(getErrorMessage(err, 'Failed to load your cooking history.')); })
            .finally(() => { if (!cancelled) setIsLoading(false); });
        return () => { cancelled = true; };
    }, []);

    const removeEntry = async (entryId) => {
        setBusyId(entryId);
        try {
            await deleteHistoryEntry(entryId);
            setEntries((prev) => prev.filter((e) => e.id !== entryId));
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, 'Could not remove this entry.'));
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
                    <h1 className="font-headline-xl text-headline-xl text-on-surface mb-space-sm">Cooking History</h1>
                    <p className="max-w-lg text-on-surface-variant">
                        Every meal you cooked with ZeroRisipa. Open a recipe and press "I cooked this" to add it here.
                    </p>
                    {entries.length > 0 && (
                        <div className="flex flex-wrap gap-space-sm mt-space-md">
                            <span className="px-space-md py-1 rounded-full bg-primary text-on-primary text-label-sm">
                                {entries.length} {entries.length === 1 ? 'meal' : 'meals'} cooked
                            </span>
                            <span className="px-space-md py-1 rounded-full border border-outline-variant text-label-sm">
                                {distinctRecipes} different {distinctRecipes === 1 ? 'recipe' : 'recipes'}
                            </span>
                        </div>
                    )}
                </header>

                {error && (
                    <div className="p-space-md mb-space-md bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>
                )}

                {isLoading && <p className="text-outline">Loading history...</p>}

                {!isLoading && entries.length === 0 && !error && (
                    <div className="flex flex-col justify-center items-center gap-space-sm h-48 bg-surface-container-low rounded-xl border border-dashed border-outline-variant text-on-surface-variant text-center px-space-md">
                        <span>You haven't logged any meals yet.</span>
                        <Link to="/recipes" className="text-primary font-label-md hover:underline">Find something to cook</Link>
                    </div>
                )}

                {groupByDay(entries).map((group) => (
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
                                            {timeLabel(entry.cooked_at)} · {entry.servings} {entry.servings === 1 ? 'serving' : 'servings'}
                                        </p>
                                    </div>
                                    <button
                                        type="button"
                                        onClick={() => removeEntry(entry.id)}
                                        disabled={busyId === entry.id}
                                        aria-label="Remove from history"
                                        title="Remove from history"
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
