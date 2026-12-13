import { DIETS, TIME_LIMITS } from '../utils/diets';

// A tag that another tag already implies is not shown, to keep cards short:
// vegan implies vegetarian, fasting with fish and lactose-free; fasting with fish implies lactose-free.
const IMPLIED_BY = {
    vegetarian: ['vegan'],
    fasting_fish: ['vegan'],
    lactose_free: ['vegan', 'fasting_fish'],
};

// Small badges, e.g. "Vegan · Fasting", from a recipe's diet_tags.
// `alwaysShow`: tags shown even when implied, e.g. the selected filters, so a vegan recipe
// found with the "Fasting with fish" filter also shows the "Fasting with fish" badge.
export default function DietBadges({ tags = [], alwaysShow = [], className = '' }) {
    const shown = DIETS.filter(
        (d) =>
            tags.includes(d.value) &&
            (alwaysShow.includes(d.value) || !(IMPLIED_BY[d.value] ?? []).some((t) => tags.includes(t))),
    );
    if (shown.length === 0) return null;
    return (
        <div className={`flex flex-wrap gap-1 ${className}`}>
            {shown.map((d) => (
                <span
                    key={d.value}
                    title={d.hint}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container text-label-sm"
                >
                    <span aria-hidden="true" className="material-symbols-outlined text-[14px]">{d.icon}</span>
                    {d.label}
                </span>
            ))}
        </div>
    );
}

const chipClass = (on) =>
    `inline-flex items-center gap-1 px-space-md h-9 rounded-full border text-label-sm font-label-md transition-colors disabled:opacity-60 ${on
        ? 'bg-primary border-primary text-on-primary'
        : 'border-outline-variant text-on-surface-variant hover:border-primary hover:text-primary'
    }`;

// Time chips: "≤ 15 min", ... `selected` is a number of minutes or null. Clicking the selected chip turns it off.
export function TimeFilterChips({ selected, onChange, disabled = false }) {
    return (
        <div className="flex flex-wrap items-center gap-space-sm" role="group" aria-label="Time filter">
            {TIME_LIMITS.map((minutes) => {
                const on = selected === minutes;
                return (
                    <button
                        key={minutes}
                        type="button"
                        onClick={() => onChange(on ? null : minutes)}
                        disabled={disabled}
                        aria-pressed={on}
                        title={`Ready in ${minutes} minutes or less (prep + cook)`}
                        className={chipClass(on)}
                    >
                        <span aria-hidden="true" className="material-symbols-outlined text-[18px]">{on ? 'check' : 'timer'}</span>
                        ≤ {minutes} min
                    </button>
                );
            })}
        </div>
    );
}

// Row of toggle chips. `selected` is a list of diet values.
export function DietFilterChips({ selected, onChange, disabled = false }) {
    const toggle = (value) =>
        onChange(selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value]);
    return (
        <div className="flex flex-wrap items-center gap-space-sm" role="group" aria-label="Diet filters">
            {DIETS.map((d) => {
                const on = selected.includes(d.value);
                return (
                    <button
                        key={d.value}
                        type="button"
                        onClick={() => toggle(d.value)}
                        disabled={disabled}
                        aria-pressed={on}
                        title={d.hint}
                        className={chipClass(on)}
                    >
                        <span aria-hidden="true" className="material-symbols-outlined text-[18px]">{on ? 'check' : d.icon}</span>
                        {d.label}
                    </button>
                );
            })}
            {selected.length > 0 && (
                <button
                    type="button"
                    onClick={() => onChange([])}
                    disabled={disabled}
                    className="text-label-sm text-primary underline disabled:opacity-60"
                >
                    Clear
                </button>
            )}
        </div>
    );
}
