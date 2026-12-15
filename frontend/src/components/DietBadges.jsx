import useI18n from '../i18n/useI18n';
import { DIETS, TIME_LIMITS } from '../utils/diets';

// A tag that another tag already implies is not shown, to keep cards short:
// vegan implies vegetarian and lactose-free; fasting with fish implies lactose-free.
// (Fasting with fish needs fish, so a vegan recipe is never tagged fasting with fish.)
const IMPLIED_BY = {
    vegetarian: ['vegan'],
    lactose_free: ['vegan', 'fasting_fish'],
};

// Small badges, e.g. "Vegan · Fasting", from a recipe's diet_tags
export default function DietBadges({ tags = [], className = '' }) {
    const { t } = useI18n();
    const shown = DIETS.filter((d) => tags.includes(d.value) && !(IMPLIED_BY[d.value] ?? []).some((t) => tags.includes(t)));
    if (shown.length === 0) return null;
    return (
        <div className={`flex flex-wrap gap-1 ${className}`}>
            {shown.map((d) => (
                <span
                    key={d.value}
                    title={t(`diet.${d.value}.hint`)}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container text-label-sm"
                >
                    <span aria-hidden="true" className="material-symbols-outlined text-[14px]">{d.icon}</span>
                    {t(`diet.${d.value}`)}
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
    const { t } = useI18n();
    return (
        <div className="flex flex-wrap items-center gap-space-sm" role="group" aria-label={t('diet.timeLabel')}>
            {TIME_LIMITS.map((minutes) => {
                const on = selected === minutes;
                return (
                    <button
                        key={minutes}
                        type="button"
                        onClick={() => onChange(on ? null : minutes)}
                        disabled={disabled}
                        aria-pressed={on}
                        title={t('diet.timeHint', { minutes })}
                        className={chipClass(on)}
                    >
                        <span aria-hidden="true" className="material-symbols-outlined text-[18px]">{on ? 'check' : 'timer'}</span>
                        {t('diet.timeChip', { minutes })}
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
    const { t } = useI18n();
    return (
        <div className="flex flex-wrap items-center gap-space-sm" role="group" aria-label={t('diet.filtersLabel')}>
            {DIETS.map((d) => {
                const on = selected.includes(d.value);
                return (
                    <button
                        key={d.value}
                        type="button"
                        onClick={() => toggle(d.value)}
                        disabled={disabled}
                        aria-pressed={on}
                        title={t(`diet.${d.value}.hint`)}
                        className={chipClass(on)}
                    >
                        <span aria-hidden="true" className="material-symbols-outlined text-[18px]">{on ? 'check' : d.icon}</span>
                        {t(`diet.${d.value}`)}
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
                    {t('pantry.clear')}
                </button>
            )}
        </div>
    );
}
