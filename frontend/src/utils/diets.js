// Diet filters (ZER-16). The backend computes each recipe's `diet_tags` from its ingredients.
// Material Symbols icon names, shown on the chips and badges. There is no plain "Fasting"
// filter: Orthodox fasting ("de post") allows exactly what Vegan allows.
export const DIETS = [
    { value: 'vegetarian', label: 'Vegetarian', icon: 'egg_alt', hint: 'No meat or fish' },
    { value: 'vegan', label: 'Vegan', icon: 'eco', hint: 'Only plants. Also fine for Orthodox fasting ("de post")' },
    { value: 'fasting_fish', label: 'Fasting with fish', icon: 'set_meal', hint: 'Vegan, but fish is allowed ("dezlegare la pește"). Vegan recipes are included too' },
    { value: 'lactose_free', label: 'Lactose-free', icon: 'no_drinks', hint: 'No milk, butter, cheese, cream or yogurt' },
    { value: 'gluten_free', label: 'Gluten-free', icon: 'grain', hint: 'No wheat, rye, barley or oats (flour, bread, pasta)' },
];

// Time filter (ZER-26): total time = prep + cook. Only one can be on.
export const TIME_LIMITS = [15, 30, 60];

const STORAGE_KEY = 'recipeDietFilters';
const TIME_STORAGE_KEY = 'recipeMaxMinutes';

export function loadSavedMaxMinutes() {
    const saved = Number(localStorage.getItem(TIME_STORAGE_KEY));
    return TIME_LIMITS.includes(saved) ? saved : null;
}

export function saveMaxMinutes(maxMinutes) {
    if (maxMinutes == null) localStorage.removeItem(TIME_STORAGE_KEY);
    else localStorage.setItem(TIME_STORAGE_KEY, String(maxMinutes));
}

// The selected filters stay after a refresh (only known values are kept)
export function loadSavedDiets() {
    try {
        const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]');
        return DIETS.map((d) => d.value).filter((value) => saved.includes(value));
    } catch {
        return [];
    }
}

export function saveDiets(diets) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(diets));
}
