import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import axiosClient, { getErrorMessage } from '../api/axiosClient';
import { getFavorites, setFavorite } from '../api/history';
import DietBadges from '../components/DietBadges';
import FavoriteButton from '../components/FavoriteButton';
import MadeDialog from '../components/MadeDialog';
import NavBar from './NavBar';
import { convert } from '../utils/units';
import useI18n from '../i18n/useI18n';

// ---------- load + normalize the recipe from the database ----------

// GET /recipes/:id, falling back to the list if that route doesn't exist
const requestRecipe = async (id) => {
    try {
        const { data } = await axiosClient.get(`/recipes/${id}`);
        return data;
    } catch (err) {
        if (err.response?.status !== 404) throw err;
        const { data } = await axiosClient.get('/recipes', { params: { limit: 100 } });
        const found = (data.items ?? data).find((r) => String(r.id) === String(id));
        if (!found) throw err;
        return found;
    }
};

// Accepts several shapes, because the exact fields of the Recipe model are not known yet.
// Check the console log below and adjust this function if something shows up empty.
const normalizeRecipe = (raw) => {
    const r = raw.recipe ?? raw;

    const steps = Array.isArray(r.steps)
        ? r.steps.map((s) => (typeof s === 'string' ? s : s.description ?? s.text ?? s.instruction ?? ''))
        : String(r.steps ?? r.instructions ?? '').split('\n').map((s) => s.trim()).filter(Boolean);

    const ingredients = (r.ingredients ?? r.recipe_ingredients ?? []).map((i) => {
        const through = i.RecipeIngredient ?? i.recipe_ingredient ?? {};
        return {
            ingredient_id: i.ingredient_id ?? i.ingredient?.id ?? (i.name ? i.id : undefined),
            name: i.name ?? i.ingredient?.name ?? '',
            quantity: Number(i.quantity ?? through.quantity ?? 0),
            unit: i.unit ?? through.unit ?? i.default_unit ?? i.ingredient?.default_unit ?? '',
        };
    });

    return {
        id: r.id,
        title: r.title ?? r.name,
        description: r.description ?? '',
        dietTags: r.diet_tags ?? [],
        servings: Number(r.servings) || 1,
        prep: Number(r.prep_time_minutes ?? r.prep_time ?? 0) || 0,
        cook: Number(r.cook_time_minutes ?? r.cook_time ?? 0) || 0,
        steps,
        ingredients,
    };
};

// ---------- compare with the pantry ----------

const round = (n) => Math.round(n * 100) / 100;

// Expired = the expiry date is before today (an item expiring today can still be used)
const todayISO = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const isExpired = (item) => Boolean(item.expiry_date) && item.expiry_date < todayISO();

// Same rules as the backend's "Made" (see utils/units.js), so both screens agree.
// Returns { status: 'ok' | 'partial' | 'missing' | 'expired' | 'unit', short?, unit?, pantryUnits? }
// `short` is in the recipe's own unit.
function checkIngredient(need, pantryItems) {
    const sameIngredient = pantryItems.filter((item) => {
        const itemId = item.ingredient?.id ?? item.ingredient_id;
        if (need.ingredient_id != null && itemId != null) return itemId === need.ingredient_id;
        return item.ingredient?.name.trim().toLowerCase() === need.name.trim().toLowerCase();
    });
    // Expired items don't count: you shouldn't cook with them
    const owned = sameIngredient.filter((item) => !isExpired(item));
    if (owned.length === 0) {
        const status = sameIngredient.length > 0 ? 'expired' : 'missing';
        return { status, short: need.quantity, unit: need.unit };
    }

    // The same ingredient can be in the pantry several times (different expiry dates),
    // possibly in different units: convert each one to the recipe's unit
    const converted = owned
        .map((item) => convert(Number(item.quantity), item.unit, need.unit, need.name))
        .filter((q) => q != null);

    if (converted.length === 0) {
        return { status: 'unit', pantryUnits: [...new Set(owned.map((item) => item.unit))].join(', ') };
    }
    const have = converted.reduce((sum, q) => sum + q, 0);
    if (round(have) >= round(need.quantity)) return { status: 'ok' };
    return { status: 'partial', short: need.quantity - have, unit: need.unit };
}

// ---------- page ----------

export default function RecipeDetail() {
    const { id } = useParams();
    const { t, unitLabel } = useI18n();

    const [recipe, setRecipe] = useState(null);
    const [pantryItems, setPantryItems] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState('');
    const [isFavorite, setIsFavorite] = useState(false);
    const [isSavingFavorite, setIsSavingFavorite] = useState(false);
    const [showMadeDialog, setShowMadeDialog] = useState(false);
    const [cookedMessage, setCookedMessage] = useState('');

    useEffect(() => {
        let cancelled = false;
        Promise.all([requestRecipe(id), axiosClient.get('/pantry')])
            .then(([recipeData, pantryRes]) => {
                if (cancelled) return;
                console.log('recipe from the backend ->', recipeData); // check this in the console (F12)
                setRecipe(normalizeRecipe(recipeData));
                setPantryItems(pantryRes.data);
            })
            .catch((err) => { if (!cancelled) setError(getErrorMessage(err, t('detail.loadFailed'))); })
            .finally(() => { if (!cancelled) setIsLoading(false); });
        return () => { cancelled = true; };
    }, [id, t]);

    // Is this recipe in the user's favorites? (loaded separately so a failure here doesn't hide the recipe)
    useEffect(() => {
        let cancelled = false;
        getFavorites()
            .then((favorites) => { if (!cancelled) setIsFavorite(favorites.some((f) => String(f.recipe.id) === String(id))); })
            .catch(() => {});
        return () => { cancelled = true; };
    }, [id]);

    const toggleFavorite = async (next) => {
        setIsSavingFavorite(true);
        try {
            await setFavorite(recipe.id, next);
            setIsFavorite(next);
        } catch (err) {
            setError(getErrorMessage(err, t('recipes.favoriteFailed')));
        } finally {
            setIsSavingFavorite(false);
        }
    };

    // "Made" confirmed: the backend removed the ingredients and logged the recipe in the history
    const handleMade = (result) => {
        setPantryItems(result.pantry); // refreshes the ingredient checks below
        setShowMadeDialog(false);
        setCookedMessage(
            result.skipped.length > 0
                ? t('detail.updatedSkipped')
                : t('detail.updated')
        );
        setError('');
    };

    const checks = recipe ? recipe.ingredients.map((ing) => ({ ing, ...checkIngredient(ing, pantryItems) })) : [];
    const missing = checks.filter((c) => c.status !== 'ok');

    return (
        <div className="min-h-screen bg-surface-container-lowest text-on-surface font-body-md">
            <NavBar />

            <main className="max-w-5xl mx-auto px-gutter-sm md:px-gutter pb-margin">
                <Link to="/recipes" className="inline-block mt-space-lg text-primary font-label-md hover:underline">
                    {t('detail.back')}
                </Link>

                {error && <div className="p-space-md mt-space-md bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>}
                {isLoading && <p className="mt-space-lg text-outline">{t('detail.loading')}</p>}

                {recipe && (
                    <>
                        <header className="py-space-md">
                            <div className="flex items-start gap-space-sm">
                                <h1 className="font-headline-xl text-headline-xl text-on-surface mb-space-sm">{recipe.title}</h1>
                                <FavoriteButton
                                    isFavorite={isFavorite}
                                    disabled={isSavingFavorite}
                                    onToggle={toggleFavorite}
                                    className="mt-1 shrink-0"
                                />
                            </div>
                            <p className="max-w-lg text-on-surface-variant">{recipe.description}</p>
                            <DietBadges tags={recipe.dietTags} className="mt-space-sm" />
                            <div className="flex flex-wrap gap-space-sm mt-space-md">
                                <span className="px-space-md py-1 rounded-full border border-outline-variant text-label-sm">{t('detail.prep', { minutes: recipe.prep })}</span>
                                <span className="px-space-md py-1 rounded-full border border-outline-variant text-label-sm">
                                    {recipe.cook === 0 ? t('detail.noCooking') : t('detail.cook', { minutes: recipe.cook })}
                                </span>
                                <span className="px-space-md py-1 rounded-full bg-primary text-on-primary text-label-sm">
                                    {t('detail.totalTime', { minutes: recipe.prep + recipe.cook })}
                                </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-space-md mt-space-md">
                                <button
                                    type="button"
                                    onClick={() => { setCookedMessage(''); setShowMadeDialog(true); }}
                                    disabled={showMadeDialog}
                                    title={t('recipes.madeTitle')}
                                    className="flex items-center gap-space-sm px-space-lg h-11 bg-primary text-on-primary rounded-full font-label-md hover:bg-primary-container transition-colors disabled:opacity-60"
                                >
                                    <span className="material-symbols-outlined text-[20px]">skillet</span>
                                    {t('recipes.made')}
                                </button>
                                {cookedMessage && (
                                    <span className="text-label-sm text-primary">
                                        {cookedMessage}{' '}
                                        <Link to="/cooking-history" className="underline">{t('detail.seeHistory')}</Link>
                                    </span>
                                )}
                            </div>
                        </header>

                        <div className="grid md:grid-cols-2 gap-space-md mt-space-md">
                            <section className="p-space-lg rounded-xl border border-outline-variant">
                                <h2 className="font-headline-md mb-space-md">{t('detail.ingredientsNeeded')}</h2>
                                <ul className="flex flex-col gap-space-sm">
                                    {checks.map(({ ing, status }) => (
                                        <li
                                            key={ing.ingredient_id ?? ing.name}
                                            className={`flex justify-between items-center px-3 py-2 rounded-lg text-body-sm ${status === 'ok' ? 'bg-surface-container-low' : 'bg-error-container text-on-error-container'
                                                }`}
                                        >
                                            <span>{ing.name} · {ing.quantity} {unitLabel(ing.unit)}</span>
                                            <span className="text-label-sm font-semibold">
                                                {t(`detail.status.${status}`)}
                                            </span>
                                        </li>
                                    ))}
                                </ul>
                            </section>

                            <section className="p-space-lg rounded-xl border border-outline-variant">
                                <h2 className="font-headline-md mb-space-md">{t('detail.missingTitle')}</h2>
                                {missing.length === 0 ? (
                                    <p className="text-on-surface-variant">{t('detail.haveEverything')}</p>
                                ) : (
                                    <ul className="flex flex-col gap-space-sm">
                                        {missing.map(({ ing, status, short, unit, pantryUnits }) => (
                                            <li key={ing.ingredient_id ?? ing.name} className="flex justify-between items-center px-3 py-2 rounded-lg bg-error-container text-on-error-container text-body-sm">
                                                <span>{ing.name}</span>
                                                <span className="text-label-sm font-semibold">
                                                    {status === 'unit'
                                                        ? t('detail.unitMismatch', { units: pantryUnits.split(', ').map(unitLabel).join(', '), unit: unitLabel(ing.unit) })
                                                        : status === 'partial'
                                                        ? t('detail.needMore', { amount: `${round(short)} ${unitLabel(unit)}` })
                                                        : status === 'expired'
                                                            ? t('detail.needFresh', { amount: `${round(short)} ${unitLabel(unit)}` })
                                                            : t('detail.need', { amount: `${round(short)} ${unitLabel(unit)}` })}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                )}
                            </section>

                            <section className="md:col-span-2 p-space-lg rounded-xl border border-outline-variant">
                                <h2 className="font-headline-md mb-space-md">{t('detail.howTo')}</h2>
                                <ol className="list-decimal pl-6 flex flex-col gap-space-sm marker:text-primary marker:font-semibold">
                                    {recipe.steps.map((step, i) => <li key={i}>{step}</li>)}
                                </ol>
                            </section>
                        </div>
                    </>
                )}
            </main>

            {showMadeDialog && recipe && (
                <MadeDialog
                    recipe={{ id: recipe.id, name: recipe.title, servings: recipe.servings }}
                    onClose={() => setShowMadeDialog(false)}
                    onDone={handleMade}
                />
            )}
        </div>
    );
}