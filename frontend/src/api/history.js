import axiosClient from './axiosClient';

// ---------- favorites ----------

// [{ recipe: {id, name, description, servings, prep_time_minutes, cook_time_minutes}, favorited_at }]
export const getFavorites = () => axiosClient.get('/favorites').then((res) => res.data);

export const setFavorite = (recipeId, isFavorite) =>
    isFavorite
        ? axiosClient.put(`/recipes/${recipeId}/favorite`)
        : axiosClient.delete(`/recipes/${recipeId}/favorite`);

// ---------- cooking history ----------

// [{ id, recipe: {...}, servings, cooked_at }], newest first
export const getCookingHistory = () => axiosClient.get('/cooking-history').then((res) => res.data);

// servings is optional (defaults to the recipe's servings)
export const recordCooked = (recipeId, servings) =>
    axiosClient
        .post('/cooking-history', servings ? { recipe_id: recipeId, servings } : { recipe_id: recipeId })
        .then((res) => res.data);

export const deleteHistoryEntry = (entryId) => axiosClient.delete(`/cooking-history/${entryId}`);

// ---------- "Made": deduct a recipe from the pantry ----------

// POST /recipes/:id/made. With dryRun: true nothing is saved, it only shows what would happen.
// Returns { dry_run, servings, deducted: [{ingredient, quantity, unit}],
//           skipped: [{ingredient, reason: 'missing' | 'not_enough' | 'unit_mismatch', short, unit}],
//           pantry: [...same as GET /pantry...], history_id }
export const markMade = (recipeId, { servings, dryRun = false } = {}) =>
    axiosClient
        .post(`/recipes/${recipeId}/made`, servings ? { servings } : {}, { params: dryRun ? { dry_run: true } : {} })
        .then((res) => res.data);
