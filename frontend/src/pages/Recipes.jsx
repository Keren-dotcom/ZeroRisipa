import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import axiosClient, { getErrorMessage } from '../api/axiosClient';
import { setFavorite } from '../api/history';
import DietBadges, { DietFilterChips, TimeFilterChips } from '../components/DietBadges';
import FavoriteButton from '../components/FavoriteButton';
import MadeDialog from '../components/MadeDialog';
import { loadSavedDiets, loadSavedMaxMinutes, saveDiets, saveMaxMinutes } from '../utils/diets';
import NavBar from './NavBar';
import useI18n from '../i18n/useI18n';

// The backend expects repeated parameters: ?diet=vegan&diet=gluten_free (not diet[]=...)
// max_minutes is left out when no time filter is on (axios skips undefined values)
// lang (only for Generate) is the language of the recipes; count/variant: see requestGenerate
const filterParams = ({ diets, maxMinutes, lang, count, variant }) => ({
    params: { diet: diets, max_minutes: maxMinutes ?? undefined, lang, count, variant },
    paramsSerializer: { indexes: null },
});

// Both return { items: [...], ttl_minutes }, with the pinned recipes first.
// With filters on (diets, time), only the recipes that fit all of them (Generate asks Gemini for those too).
const requestCurrent = (filters) => axiosClient.get('/recipes/current', filterParams(filters)).then((res) => res.data);
// "Generate recipes" is fast in two ways:
// 1. /suggest-saved answers at once with recipes already in the database that use the expiring food;
// 2. Gemini is asked for 2 recipes 3 times in parallel (one kind of dish each: mains, light meals,
//    breakfast/snacks) instead of 6 at once, so new recipes show up after a few seconds, one batch at a time.
const AI_VARIANTS = [0, 1, 2];
const RECIPES_PER_REQUEST = 2;
const requestSaved = (filters) => axiosClient.post('/recipes/suggest-saved', null, filterParams(filters)).then((res) => res.data);
const requestGenerate = (filters, variant) =>
    axiosClient
        .post('/recipes/generate', null, filterParams({ ...filters, count: RECIPES_PER_REQUEST, variant }))
        .then((res) => res.data);

// Converts a value to a number (the API may send "10" as a string or Decimal); anything invalid becomes 0
const toMinutes = (value) => {
    const n = Number(value);
    return Number.isFinite(n) ? n : 0;
};

// Reads the first field name that exists, so a different naming (prepTime, prep_time...) still works
const prepTime = (recipe) =>
    toMinutes(recipe.prep_time_minutes ?? recipe.prep_time ?? recipe.prepTime ?? recipe.prep_time_min);
const cookTime = (recipe) =>
    toMinutes(recipe.cook_time_minutes ?? recipe.cook_time ?? recipe.cookTime ?? recipe.cook_time_min);
const totalTime = (recipe) => prepTime(recipe) + cookTime(recipe);

export default function Recipes() {
    const { t, lang } = useI18n();
    const [recipes, setRecipes] = useState([]);
    const [ttlMinutes, setTtlMinutes] = useState(15);
    const [isLoading, setIsLoading] = useState(true);
    const [isGenerating, setIsGenerating] = useState(false);
    const [pendingAi, setPendingAi] = useState(0); // Gemini requests still running
    const [pinningId, setPinningId] = useState(null);
    const [favoritingId, setFavoritingId] = useState(null);
    const [error, setError] = useState('');
    const [madeRecipe, setMadeRecipe] = useState(null); // recipe whose "Made" dialog is open
    const [madeMessage, setMadeMessage] = useState('');
    const [diets, setDiets] = useState(loadSavedDiets); // selected diet filters, e.g. ['vegan']
    const [maxMinutes, setMaxMinutes] = useState(loadSavedMaxMinutes); // time filter, e.g. 30, or null
    const hasFilters = diets.length > 0 || maxMinutes != null;

    const applyData = (data) => {
        setRecipes(data.items);
        setTtlMinutes(data.ttl_minutes);
    };

    // When the page opens (and whenever the filters change), show the pinned recipes and the ones
    // generated in the last 15 minutes. State is only set in the promise callbacks, never directly in the effect.
    useEffect(() => {
        let cancelled = false;
        requestCurrent({ diets, maxMinutes })
            .then((data) => { if (!cancelled) { applyData(data); setError(''); } })
            .catch((err) => { if (!cancelled) setError(getErrorMessage(err, t('recipes.loadFailed'))); })
            .finally(() => { if (!cancelled) setIsLoading(false); });
        return () => { cancelled = true; };
    }, [diets, maxMinutes, t]);

    const changeDiets = (next) => {
        saveDiets(next);
        setIsLoading(true);
        setDiets(next);
    };

    const changeMaxMinutes = (next) => {
        saveMaxMinutes(next);
        setIsLoading(true);
        setMaxMinutes(next);
    };

    const handleGenerate = async () => {
        const filters = { diets, maxMinutes, lang };
        setIsGenerating(true);
        setPendingAi(AI_VARIANTS.length);
        setError('');
        // Each answer is the whole current list, so the cards grow as the answers arrive
        const saved = requestSaved(filters).then(applyData);
        const generated = AI_VARIANTS.map((variant) =>
            requestGenerate(filters, variant)
                .then(applyData)
                .finally(() => setPendingAi((n) => n - 1)),
        );
        const results = await Promise.allSettled([saved, ...generated]);
        // Only an error if no new AI recipe came; the saved ones may still be on screen
        const aiResults = results.slice(1);
        if (aiResults.every((r) => r.status === 'rejected')) {
            setError(getErrorMessage(aiResults[0].reason, t('recipes.generateFailed')));
        }
        setIsGenerating(false);
    };

    const togglePin = async (recipe) => {
        setPinningId(recipe.id);
        try {
            if (recipe.is_pinned) await axiosClient.delete(`/recipes/${recipe.id}/pin`);
            else await axiosClient.put(`/recipes/${recipe.id}/pin`);
            applyData(await requestCurrent({ diets, maxMinutes })); // the server decides the order: pinned first
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, t('recipes.pinFailed')));
        } finally {
            setPinningId(null);
        }
    };

    const toggleFavorite = async (recipe, isFavorite) => {
        setFavoritingId(recipe.id);
        try {
            await setFavorite(recipe.id, isFavorite);
            setRecipes((prev) => prev.map((r) => (r.id === recipe.id ? { ...r, is_favorite: isFavorite } : r)));
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, t('recipes.favoriteFailed')));
        } finally {
            setFavoritingId(null);
        }
    };

    const showEmpty = !isLoading && !isGenerating && recipes.length === 0 && !error;

    return (
        <div className="min-h-screen bg-surface-container-lowest text-on-surface font-body-md">
            <NavBar />

            <main className="max-w-5xl mx-auto px-gutter-sm md:px-gutter pb-margin">
                <header className="py-space-xl">
                    <h1 className="font-headline-xl text-headline-xl text-on-surface mb-space-sm">{t('recipes.title')}</h1>
                    <p className="max-w-lg text-on-surface-variant">
                        {t('recipes.subtitle')}
                    </p>
                </header>

                <div className="mb-space-md flex flex-col gap-space-sm">
                    <DietFilterChips selected={diets} onChange={changeDiets} disabled={isGenerating} />
                    <TimeFilterChips selected={maxMinutes} onChange={changeMaxMinutes} disabled={isGenerating} />
                </div>

                <button
                    onClick={handleGenerate}
                    disabled={isGenerating}
                    className="px-space-xl h-12 bg-primary text-on-primary rounded-full font-label-md hover:bg-primary-container transition-colors disabled:opacity-60"
                >
                    {isGenerating ? t('recipes.generating') : t('recipes.generate')}
                </button>

                {pendingAi > 0 && (
                    <p className="mt-space-sm flex items-center gap-2 text-label-sm text-primary" role="status">
                        <span className="material-symbols-outlined animate-spin text-[18px]">progress_activity</span>
                        {t('recipes.aiPending', { count: pendingAi * RECIPES_PER_REQUEST })}
                    </p>
                )}

                {recipes.length > 0 && (
                    <p className="mt-space-sm text-label-sm text-on-surface-variant">
                        {t('recipes.pinHint', { minutes: ttlMinutes })}
                    </p>
                )}

                {madeMessage && (
                    <div className="p-space-md mt-space-md bg-primary-container text-on-primary-container rounded-lg font-label-md">
                        {madeMessage}{' '}
                        <Link to="/pantry" className="underline">{t('recipes.seePantry')}</Link>
                    </div>
                )}

                {error && (
                    <div className="p-space-md mt-space-md bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>
                )}

                {isLoading && <p className="mt-space-xl text-outline">{t('recipes.loading')}</p>}

                {showEmpty && (
                    <div className="mt-space-xl flex justify-center items-center h-48 bg-surface-container-low rounded-xl border border-dashed border-outline-variant text-on-surface-variant text-center px-space-md">
                        {hasFilters
                            ? t('recipes.emptyFiltered')
                            : t('recipes.empty')}
                    </div>
                )}

                {!isLoading && recipes.length > 0 && (
                    <div className="mt-space-lg grid sm:grid-cols-2 lg:grid-cols-3 gap-space-md">
                        {recipes.map((recipe) => (
                            <div
                                key={recipe.id}
                                className={`relative rounded-xl border bg-surface-container-lowest hover:shadow-sm transition ${recipe.is_pinned ? 'border-primary' : 'border-outline-variant hover:border-primary'
                                    }`}
                            >
                                <Link to={`/recipes/${recipe.id}`} className="block p-space-md pb-14 min-h-44">
                                    <h3 className="font-headline-sm text-on-surface mb-space-sm pr-20">
                                        {recipe.title ?? recipe.name}
                                    </h3>
                                    <p className="text-body-sm text-on-surface-variant">{recipe.description}</p>
                                    <DietBadges tags={recipe.diet_tags} className="mt-space-sm" />
                                    {totalTime(recipe) > 0 && (
                                        <p className="text-label-sm text-primary mt-space-sm">
                                            {t('common.minTotal', { minutes: totalTime(recipe) })}
                                            {prepTime(recipe) > 0 && cookTime(recipe) > 0 &&
                                                t('recipes.prepCook', { prep: prepTime(recipe), cook: cookTime(recipe) })}
                                        </p>
                                    )}
                                </Link>

                                {/* The heart, pin and Made buttons are next to the link, not inside it, so clicking them does not open the recipe */}
                                <button
                                    type="button"
                                    onClick={() => { setMadeMessage(''); setMadeRecipe(recipe); }}
                                    title={t('recipes.madeTitle')}
                                    className="absolute bottom-3 right-3 flex items-center gap-1 px-3 h-8 rounded-full border border-primary text-primary text-label-sm font-label-md hover:bg-primary hover:text-on-primary transition-colors"
                                >
                                    <span className="material-symbols-outlined text-[18px]">skillet</span>
                                    {t('recipes.made')}
                                </button>
                                <FavoriteButton
                                    isFavorite={Boolean(recipe.is_favorite)}
                                    disabled={favoritingId === recipe.id}
                                    onToggle={(next) => toggleFavorite(recipe, next)}
                                    className="absolute top-3 right-12"
                                />
                                <button
                                    type="button"
                                    onClick={() => togglePin(recipe)}
                                    disabled={pinningId === recipe.id}
                                    aria-pressed={recipe.is_pinned}
                                    aria-label={recipe.is_pinned ? t('recipes.unpin') : t('recipes.pin')}
                                    title={recipe.is_pinned ? t('recipes.unpin') : t('recipes.pin')}
                                    className="absolute top-3 right-3 w-8 h-8 grid place-items-center rounded-full hover:bg-surface-variant transition-colors disabled:opacity-60"
                                >
                                    <svg
                                        viewBox="0 0 24 24"
                                        strokeWidth="2"
                                        strokeLinecap="round"
                                        strokeLinejoin="round"
                                        className={`w-5 h-5 ${recipe.is_pinned
                                            ? 'fill-primary stroke-primary'
                                            : 'fill-none stroke-current text-on-surface-variant'
                                            }`}
                                    >
                                        <path d="M12 17v5" />
                                        <path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z" />
                                    </svg>
                                </button>
                            </div>
                        ))}
                    </div>
                )}
            </main>

            {madeRecipe && (
                <MadeDialog
                    recipe={{ id: madeRecipe.id, name: madeRecipe.title ?? madeRecipe.name, servings: madeRecipe.servings }}
                    onClose={() => setMadeRecipe(null)}
                    onDone={() => {
                        setMadeMessage(t('recipes.pantryUpdatedFor', { name: madeRecipe.title ?? madeRecipe.name }));
                        setMadeRecipe(null);
                    }}
                />
            )}
        </div>
    );
}
