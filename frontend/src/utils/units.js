// Unit conversions for comparing recipe quantities with pantry quantities.
// Same rules as the backend (backend/app/services/units.py), keep the two in sync:
// weight -> g, volume -> ml (1 tsp = 5 ml, 1 tbsp = 15 ml, 1 cup = 240 ml),
// g <-> ml with the ingredient's density (unknown ingredients count as water, 1 g/ml).
// Counted units (pcs, clove, slice...) only match themselves.

const UNITS = {
    mg: ['g', 0.001],
    g: ['g', 1],
    kg: ['g', 1000],
    ml: ['ml', 1],
    cl: ['ml', 10],
    dl: ['ml', 100],
    l: ['ml', 1000],
    pinch: ['ml', 0.3],
    tsp: ['ml', 5],
    tbsp: ['ml', 15],
    cup: ['ml', 240],
};

const ALIASES = {
    gram: 'g', grams: 'g', kilogram: 'kg', kilograms: 'kg',
    litre: 'l', liter: 'l', litres: 'l', liters: 'l',
    teaspoon: 'tsp', teaspoons: 'tsp', tablespoon: 'tbsp', tablespoons: 'tbsp',
    cups: 'cup', pinches: 'pinch',
};

// Grams per millilitre, matched on whole words of the ingredient name, longest key first
const DENSITY_G_PER_ML = {
    salt: 1.2,
    sugar: 0.85,
    'powdered sugar': 0.56,
    flour: 0.53,
    oil: 0.92,
    butter: 0.96,
    honey: 1.42,
    rice: 0.85,
    'rolled oats': 0.41,
    oats: 0.41,
    milk: 1.03,
    yogurt: 1.03,
    'sour cream': 1.0,
    cream: 1.0,
    water: 1.0,
    vinegar: 1.01,
    'soy sauce': 1.15,
    'tomato paste': 1.1,
    pepper: 0.5,
    paprika: 0.46,
    cinnamon: 0.56,
    cocoa: 0.5,
    'baking powder': 0.9,
    'baking soda': 0.9,
    yeast: 0.6,
};
const DENSITY_KEYS = Object.keys(DENSITY_G_PER_ML).sort((a, b) => b.length - a.length);

export const normalizeUnit = (unit) => {
    const u = String(unit ?? '').trim().toLowerCase().replace(/\.$/, '');
    return ALIASES[u] ?? u;
};

// { factor, base }: how many base units one `unit` is. "kg" -> { factor: 1000, base: 'g' }
export const unitFactor = (unit) => {
    const u = normalizeUnit(unit);
    const [base, factor] = UNITS[u] ?? [u, 1];
    return { factor, base };
};

export const density = (ingredientName) => {
    const words = String(ingredientName ?? '').toLowerCase().match(/[a-z]+/g) ?? [];
    const text = ` ${words.join(' ')} `;
    const key = DENSITY_KEYS.find((k) => text.includes(` ${k} `));
    return key ? DENSITY_G_PER_ML[key] : 1;
};

// How many `toBase` units one `fromBase` unit is for this ingredient, or null if they can't be compared
export const conversionFactor = (fromBase, toBase, ingredientName) => {
    if (fromBase === toBase) return 1;
    if (fromBase === 'ml' && toBase === 'g') return density(ingredientName);
    if (fromBase === 'g' && toBase === 'ml') return 1 / density(ingredientName);
    return null;
};

// Converts `quantity` of `fromUnit` into `toUnit` for this ingredient, or null if not comparable
export const convert = (quantity, fromUnit, toUnit, ingredientName) => {
    const from = unitFactor(fromUnit);
    const to = unitFactor(toUnit);
    const factor = conversionFactor(from.base, to.base, ingredientName);
    if (factor == null) return null;
    return (quantity * from.factor * factor) / to.factor;
};
