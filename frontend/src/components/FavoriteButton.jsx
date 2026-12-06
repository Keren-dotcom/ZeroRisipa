// Heart button that adds/removes a recipe from favorites.
// The parent keeps the state: pass isFavorite and an onToggle(nextValue) callback.
export default function FavoriteButton({ isFavorite, onToggle, disabled = false, className = '' }) {
    const label = isFavorite ? 'Remove from favorites' : 'Add to favorites';
    return (
        <button
            type="button"
            onClick={() => onToggle(!isFavorite)}
            disabled={disabled}
            aria-pressed={isFavorite}
            aria-label={label}
            title={label}
            className={`w-8 h-8 grid place-items-center rounded-full hover:bg-surface-variant transition-colors disabled:opacity-60 ${className}`}
        >
            <span
                className={`material-symbols-outlined text-[22px] ${isFavorite ? 'text-tertiary' : 'text-on-surface-variant'}`}
                style={{ fontVariationSettings: `'FILL' ${isFavorite ? 1 : 0}` }}
            >
                favorite
            </span>
        </button>
    );
}
