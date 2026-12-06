import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getErrorMessage } from '../api/axiosClient';
import { getFavorites, setFavorite } from '../api/history';
import DietBadges from '../components/DietBadges';
import FavoriteButton from '../components/FavoriteButton';
import NavBar from './NavBar';

const totalTime = (recipe) => (Number(recipe.prep_time_minutes) || 0) + (Number(recipe.cook_time_minutes) || 0);

export default function FavoriteRecipes() {
    const [favorites, setFavorites] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [busyId, setBusyId] = useState(null);
    const [error, setError] = useState('');

    useEffect(() => {
        let cancelled = false;
        getFavorites()
            .then((data) => { if (!cancelled) setFavorites(data); })
            .catch((err) => { if (!cancelled) setError(getErrorMessage(err, 'Failed to load your favorite recipes.')); })
            .finally(() => { if (!cancelled) setIsLoading(false); });
        return () => { cancelled = true; };
    }, []);

    const removeFavorite = async (recipeId) => {
        setBusyId(recipeId);
        try {
            await setFavorite(recipeId, false);
            setFavorites((prev) => prev.filter((f) => f.recipe.id !== recipeId));
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, 'Could not remove the recipe from favorites.'));
        } finally {
            setBusyId(null);
        }
    };

    return (
        <div className="min-h-screen bg-surface-container-lowest text-on-surface font-body-md">
            <NavBar />

            <main className="max-w-5xl mx-auto px-gutter-sm md:px-gutter pb-margin">
                <header className="py-space-xl">
                    <h1 className="font-headline-xl text-headline-xl text-on-surface mb-space-sm">Favorite Recipes</h1>
                    <p className="max-w-lg text-on-surface-variant">
                        The recipes you loved. Tap the heart on any recipe to add it here.
                    </p>
                </header>

                {error && (
                    <div className="p-space-md mb-space-md bg-error-container text-on-error-container rounded-lg font-label-md">{error}</div>
                )}

                {isLoading && <p className="text-outline">Loading favorites...</p>}

                {!isLoading && favorites.length === 0 && !error && (
                    <div className="flex flex-col justify-center items-center gap-space-sm h-48 bg-surface-container-low rounded-xl border border-dashed border-outline-variant text-on-surface-variant text-center px-space-md">
                        <span>No favorite recipes yet.</span>
                        <Link to="/recipes" className="text-primary font-label-md hover:underline">Browse recipes</Link>
                    </div>
                )}

                {!isLoading && favorites.length > 0 && (
                    <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-space-md">
                        {favorites.map(({ recipe }) => (
                            <div
                                key={recipe.id}
                                className="relative rounded-xl border border-outline-variant hover:border-primary bg-surface-container-lowest hover:shadow-sm transition"
                            >
                                <Link to={`/recipes/${recipe.id}`} className="block p-space-md min-h-44">
                                    <h3 className="font-headline-sm text-on-surface mb-space-sm pr-10">{recipe.name}</h3>
                                    <p className="text-body-sm text-on-surface-variant">{recipe.description}</p>
                                    <DietBadges tags={recipe.diet_tags} className="mt-space-sm" />
                                    {totalTime(recipe) > 0 && (
                                        <p className="text-label-sm text-primary mt-space-sm">{totalTime(recipe)} min total</p>
                                    )}
                                </Link>
                                <FavoriteButton
                                    isFavorite
                                    disabled={busyId === recipe.id}
                                    onToggle={() => removeFavorite(recipe.id)}
                                    className="absolute top-3 right-3"
                                />
                            </div>
                        ))}
                    </div>
                )}
            </main>
        </div>
    );
}
