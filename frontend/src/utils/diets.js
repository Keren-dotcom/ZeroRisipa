// Diet filters (ZER-16). The backend computes each recipe's `diet_tags` from its ingredients.
// Material Symbols icon names, shown on the chips and badges.
export const DIETS = [
    { value: 'vegetarian', label: 'Vegetarian', icon: 'egg_alt' },
    { value: 'vegan', label: 'Vegan', icon: 'eco' },
    { value: 'fasting', label: 'Fasting', icon: 'spa' },
    { value: 'fasting_fish', label: 'Fasting with fish', icon: 'set_meal' },
];

const STORAGE_KEY = 'recipeDietFilters';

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
