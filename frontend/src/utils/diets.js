// Diet filters (ZER-16). The backend computes each recipe's `diet_tags` from its ingredients.
// Material Symbols icon names, shown on the chips and badges. Names and hints are in
// i18n/translations.js (diet.<value> and diet.<value>.hint). There is no plain "Fasting"
// filter: Orthodox fasting ("de post") allows exactly what Vegan allows.
export const DIETS = [
    { value: 'vegetarian', icon: 'egg_alt' },
    { value: 'vegan', icon: 'eco' },
    { value: 'fasting_fish', icon: 'set_meal' },
    { value: 'lactose_free', icon: 'no_drinks' },
    { value: 'gluten_free', icon: 'grain' },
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
