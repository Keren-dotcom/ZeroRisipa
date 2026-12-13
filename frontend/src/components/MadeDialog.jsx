import { useEffect, useState } from 'react';
import { getErrorMessage } from '../api/axiosClient';
import { markMade } from '../api/history';

const round = (n) => Math.round(Number(n) * 100) / 100;

const SKIP_TEXT = {
    missing: 'missing from your pantry',
    not_enough: 'not enough in your pantry',
    unit_mismatch: "in your pantry in a unit that can't be converted (e.g. pcs), not removed",
    expired: 'only expired in your pantry, not used',
};

// Confirmation dialog for the "Made" button (ZER-18).
// Opens with a preview (dry run) of what will be removed from the pantry; Confirm saves it.
// Props: recipe = { id, name, servings }, onClose(), onDone(result) after a successful save.
export default function MadeDialog({ recipe, onClose, onDone }) {
    const [servings, setServings] = useState(recipe.servings || 1);
    const [preview, setPreview] = useState(null);
    const [isLoading, setIsLoading] = useState(true);
    const [isSaving, setIsSaving] = useState(false);
    const [error, setError] = useState('');

    // Preview again whenever the servings change (small delay so typing "12" makes one request)
    useEffect(() => {
        const value = Number(servings);
        if (!Number.isInteger(value) || value < 1) return undefined;
        let cancelled = false;
        const timer = setTimeout(() => {
            setIsLoading(true);
            markMade(recipe.id, { servings: value, dryRun: true })
                .then((data) => { if (!cancelled) { setPreview(data); setError(''); } })
                .catch((err) => { if (!cancelled) setError(getErrorMessage(err, 'Could not check your pantry.')); })
                .finally(() => { if (!cancelled) setIsLoading(false); });
        }, 300);
        return () => { cancelled = true; clearTimeout(timer); };
    }, [recipe.id, servings]);

    const confirm = async () => {
        setIsSaving(true);
        try {
            const result = await markMade(recipe.id, { servings: Number(servings) });
            onDone(result);
        } catch (err) {
            setError(getErrorMessage(err, 'Could not update your pantry.'));
            setIsSaving(false);
        }
    };

    const servingsValid = Number.isInteger(Number(servings)) && Number(servings) >= 1;
    const busy = isLoading || isSaving;

    return (
        <div
            className="fixed inset-0 z-50 bg-on-surface/40 backdrop-blur-xs flex items-center justify-center p-4"
            role="dialog"
            aria-modal="true"
            aria-labelledby="made-dialog-title"
        >
            <div className="w-full max-w-md max-h-[90vh] overflow-y-auto bg-surface-container-lowest rounded-xl p-6 shadow-xl border border-outline-variant/40">
                <div className="flex items-center justify-between mb-4">
                    <h2 id="made-dialog-title" className="font-headline-md text-headline-md text-on-surface">
                        Made {recipe.name}?
                    </h2>
                    <button
                        type="button"
                        onClick={onClose}
                        disabled={isSaving}
                        aria-label="Close"
                        className="w-8 h-8 rounded-full hover:bg-surface-container flex items-center justify-center text-on-surface-variant"
                    >
                        <span className="material-symbols-outlined text-[20px]">close</span>
                    </button>
                </div>

                <label className="flex items-center gap-3 font-label-md text-label-md text-on-surface-variant">
                    Servings
                    <input
                        type="number"
                        min="1"
                        max="100"
                        step="1"
                        value={servings}
                        onChange={(e) => setServings(e.target.value)}
                        className="w-20 h-10 px-3 bg-surface-container-low rounded-lg outline-none focus:ring-2 focus:ring-primary"
                    />
                </label>

                {error && (
                    <div className="p-space-md mt-4 bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>
                )}

                {isLoading && !preview && <p className="mt-4 text-outline">Checking your pantry...</p>}

                {preview && (
                    <div className={`mt-4 flex flex-col gap-4 ${isLoading ? 'opacity-60' : ''}`}>
                        <section>
                            <h3 className="font-label-md text-on-surface mb-2">Will be removed from your pantry</h3>
                            {preview.deducted.length === 0 ? (
                                <p className="text-body-sm text-on-surface-variant">Nothing, none of the ingredients are in your pantry.</p>
                            ) : (
                                <ul className="flex flex-col gap-1">
                                    {preview.deducted.map((d) => (
                                        <li key={d.ingredient_id} className="flex justify-between px-3 py-2 rounded-lg bg-surface-container-low text-body-sm">
                                            <span>{d.ingredient}</span>
                                            <span className="font-semibold">-{round(d.quantity)} {d.unit}</span>
                                        </li>
                                    ))}
                                </ul>
                            )}
                        </section>

                        {preview.skipped.length > 0 && (
                            <section>
                                <h3 className="font-label-md text-on-surface mb-2">Not removed from your pantry</h3>
                                <ul className="flex flex-col gap-1">
                                    {preview.skipped.map((s) => (
                                        <li key={`${s.ingredient_id}-${s.reason}`} className="flex justify-between gap-3 px-3 py-2 rounded-lg bg-error-container text-on-error-container text-body-sm">
                                            <span>{s.ingredient}</span>
                                            <span className="text-right">{round(s.short)} {s.unit}, {SKIP_TEXT[s.reason] ?? s.reason}</span>
                                        </li>
                                    ))}
                                </ul>
                            </section>
                        )}
                        <p className="text-label-sm text-on-surface-variant">
                            Ingredients expiring soonest are used first, expired ones are never used. Spoons and cups are converted to grams or millilitres. The recipe is also added to your cooking history.
                        </p>
                    </div>
                )}

                <div className="flex justify-end gap-3 mt-6">
                    <button
                        type="button"
                        onClick={onClose}
                        disabled={isSaving}
                        className="px-space-lg h-11 rounded-full border border-outline-variant font-label-md hover:bg-surface-container transition-colors disabled:opacity-60"
                    >
                        Cancel
                    </button>
                    <button
                        type="button"
                        onClick={confirm}
                        disabled={busy || !preview || !servingsValid}
                        className="px-space-lg h-11 bg-primary text-on-primary rounded-full font-label-md hover:bg-primary-container transition-colors disabled:opacity-60"
                    >
                        {isSaving ? 'Updating...' : 'Confirm'}
                    </button>
                </div>
            </div>
        </div>
    );
}
