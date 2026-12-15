import { useState, useEffect, useMemo } from 'react';
import axiosClient, { getErrorMessage } from '../api/axiosClient';
import NavBar from './NavBar';
import useI18n from '../i18n/useI18n';

// Units offered in the form (the seed data uses pcs, g, ml, clove, slice)
const UNITS = ['pcs', 'g', 'kg', 'ml', 'clove', 'slice'];
const EMPTY_FORM = { name: '', quantity: '', unit: 'pcs', expiryDate: '' };

const byExpiry = (a, b) => a.expiry_date.localeCompare(b.expiry_date);

const formatDate = (date) => {
    const y = date.getFullYear();
    const m = String(date.getMonth() + 1).padStart(2, '0');
    const d = String(date.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
};

const getDaysUntilExpiry = (dateString) => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const target = new Date(`${dateString}T00:00:00`);
    return Math.round((target - today) / (1000 * 3600 * 24));
};

const getQuantityStep = (unit) => {
    if (unit === 'g' || unit === 'ml') return 50;
    if (unit === 'kg') return 0.5;
    return 1;
};

const getExpiryBadge = (days, t) => {
    if (days < 0) {
        return {
            classes: 'bg-error-container text-on-error-container',
            icon: 'error',
            label: days === -1 ? t('pantry.expiredYesterday') : t('pantry.expiredDaysAgo', { days: Math.abs(days) }),
        };
    }
    if (days === 0) {
        return {
            classes: 'bg-error-container text-on-error-container animate-pulse',
            icon: 'priority_high',
            label: t('pantry.expiresToday'),
        };
    }
    if (days === 1) {
        return {
            classes: 'bg-error-container text-on-error-container animate-pulse',
            icon: 'priority_high',
            label: t('pantry.expiresTomorrow'),
        };
    }
    if (days <= 3) {
        return {
            classes: 'bg-error-container text-on-error-container',
            icon: 'schedule',
            label: t('pantry.expiresInDays', { days }),
        };
    }
    if (days <= 6) {
        return {
            classes: 'bg-surface-container-high text-on-surface-variant',
            icon: 'timer',
            label: t('pantry.expiresInDays', { days }),
        };
    }
    return {
        classes: 'bg-secondary-container text-on-secondary-container',
        icon: 'check_circle',
        label: t('pantry.expiresInDays', { days }),
    };
};

export default function Pantry() {
    const { t, unitLabel } = useI18n();
    const [items, setItems] = useState([]);
    const [ingredientsCatalog, setIngredientsCatalog] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState('');

    // Search & filter state
    const [searchQuery, setSearchQuery] = useState('');
    const [activeFilter, setActiveFilter] = useState('all');

    // Add item modal state
    const [showAddModal, setShowAddModal] = useState(false);
    const [formData, setFormData] = useState(EMPTY_FORM);
    const [isSaving, setIsSaving] = useState(false);

    // Inline edit drawer state
    const [editingId, setEditingId] = useState(null);
    const [editDraft, setEditDraft] = useState({ quantity: 1, unit: 'pcs', expiryDate: '' });

    useEffect(() => {
        const fetchData = async () => {
            try {
                const [catalogRes, pantryRes] = await Promise.all([
                    axiosClient.get('/ingredients', { params: { limit: 100 } }),
                    axiosClient.get('/pantry'),
                ]);
                setIngredientsCatalog(catalogRes.data);
                setItems(pantryRes.data);
                setError('');
            } catch (err) {
                setError(getErrorMessage(err, t('pantry.loadFailed')));
            } finally {
                setIsLoading(false);
            }
        };
        fetchData();
    }, [t]);

    // Live metrics for the Bento widget
    const metrics = useMemo(() => {
        let expiringSoon = 0;
        let expired = 0;
        items.forEach((item) => {
            const days = getDaysUntilExpiry(item.expiry_date);
            if (days < 0) expired += 1;
            else if (days <= 3) expiringSoon += 1;
        });
        return { total: items.length, expiringSoon, expired };
    }, [items]);

    // Filtered list
    const filteredItems = useMemo(() => {
        const query = searchQuery.trim().toLowerCase();
        return items.filter((item) => {
            const matchesQuery = !query || item.ingredient.name.toLowerCase().includes(query);
            const days = getDaysUntilExpiry(item.expiry_date);
            let matchesFilter = true;
            if (activeFilter === 'expiring') matchesFilter = days >= 0 && days <= 3;
            else if (activeFilter === 'expired') matchesFilter = days < 0;
            else if (activeFilter === 'fresh') matchesFilter = days > 3;
            return matchesQuery && matchesFilter;
        });
    }, [items, searchQuery, activeFilter]);

    const findIngredient = (name) =>
        ingredientsCatalog.find((ing) => ing.name.toLowerCase() === name.trim().toLowerCase());

    const handleNameChange = (name) => {
        const ingredient = findIngredient(name);
        setFormData({ ...formData, name, unit: ingredient?.default_unit ?? formData.unit });
    };

    const resolveIngredient = async (name) => {
        const known = findIngredient(name);
        if (known) return known;
        try {
            const response = await axiosClient.post('/ingredients', {
                name: name.trim(),
                default_unit: formData.unit,
            });
            setIngredientsCatalog((prev) =>
                [...prev, response.data].sort((a, b) => a.name.localeCompare(b.name)),
            );
            return response.data;
        } catch (err) {
            if (err.response?.status !== 409) throw err;
            const { data } = await axiosClient.get('/ingredients', { params: { q: name.trim(), limit: 100 } });
            const match = data.find((ing) => ing.name.toLowerCase() === name.trim().toLowerCase());
            if (!match) throw err;
            setIngredientsCatalog((prev) => [...prev, match]);
            return match;
        }
    };

    const handleAddSubmit = async (e) => {
        e.preventDefault();
        setIsSaving(true);
        try {
            const ingredient = await resolveIngredient(formData.name);
            const payload = {
                ingredient_id: ingredient.id,
                quantity: formData.quantity,
                unit: formData.unit,
                expiry_date: formData.expiryDate,
            };
            const response = await axiosClient.post('/pantry', payload);
            setItems((prev) => [...prev, response.data].sort(byExpiry));
            setFormData(EMPTY_FORM);
            setShowAddModal(false);
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, t('pantry.saveFailed')));
        } finally {
            setIsSaving(false);
        }
    };

    const openEditDrawer = (item) => {
        if (editingId === item.id) {
            setEditingId(null);
            return;
        }
        setEditingId(item.id);
        setEditDraft({
            quantity: Number(item.quantity),
            unit: item.unit,
            expiryDate: item.expiry_date,
        });
    };

    const adjustDraftQuantity = (delta) => {
        setEditDraft((prev) => {
            const next = Math.round((Number(prev.quantity) + delta) * 100) / 100;
            return next > 0 ? { ...prev, quantity: next } : prev;
        });
    };

    const addDraftDays = (daysToAdd) => {
        setEditDraft((prev) => {
            const base = prev.expiryDate ? new Date(`${prev.expiryDate}T00:00:00`) : new Date();
            base.setDate(base.getDate() + daysToAdd);
            return { ...prev, expiryDate: formatDate(base) };
        });
    };

    const handleSaveEdit = async (item) => {
        try {
            const payload = {
                ingredient_id: item.ingredient.id,
                quantity: editDraft.quantity,
                unit: editDraft.unit,
                expiry_date: editDraft.expiryDate,
            };
            const response = await axiosClient.patch(`/pantry/${item.id}`, payload);
            setItems((prev) =>
                prev.map((row) => (row.id === item.id ? response.data : row)).sort(byExpiry),
            );
            setEditingId(null);
            setError('');
        } catch (err) {
            setError(getErrorMessage(err, t('pantry.updateFailed')));
        }
    };

    const handleDelete = async (id) => {
        if (!window.confirm(t('pantry.deleteConfirm'))) return;
        try {
            await axiosClient.delete(`/pantry/${id}`);
            setItems((prev) => prev.filter((item) => item.id !== id));
            if (editingId === id) setEditingId(null);
        } catch (err) {
            setError(getErrorMessage(err, t('pantry.deleteFailed')));
        }
    };

    const resetFilters = () => {
        setSearchQuery('');
        setActiveFilter('all');
    };

    return (
        <div className="min-h-screen bg-surface font-body-md text-on-surface antialiased">
            <NavBar />

            <main className="w-full min-h-[calc(100vh-80px)]">
                <div className="max-w-[1440px] w-full mx-auto px-6 lg:px-12 py-10">
                    {/* Top Summary & Visual Ribbon */}
                    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 mb-8 items-stretch">
                        <div className="lg:col-span-8 flex flex-col justify-center">
                            <h1 className="font-display-lg text-display-lg text-on-surface tracking-tight">
                                {t('pantry.title')}
                            </h1>
                            <p className="font-body-md text-body-md text-on-surface-variant mt-2 max-w-2xl">
                                {t('pantry.subtitle')}
                            </p>
                        </div>

                        {/* Quick Metrics Bento Widget */}
                        <div className="lg:col-span-4 bg-surface-container-low rounded-xl p-5 shadow-sm flex flex-col justify-between">
                            <div className="flex items-center gap-2">
                                <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-secondary-container text-on-secondary-container">
                                    <span className="material-symbols-outlined text-[16px]">kitchen</span>
                                </span>
                                <span className="font-label-md text-label-md uppercase tracking-wider text-primary font-bold">
                                    {t('pantry.tracker')}
                                </span>
                            </div>

                            <div className="grid grid-cols-3 gap-2 my-4">
                                <div className="bg-surface-container-lowest rounded-lg p-3 text-center shadow-sm">
                                    <span className="font-headline-lg text-headline-lg text-on-surface block">
                                        {metrics.total}
                                    </span>
                                    <span className="font-label-sm text-label-sm text-on-surface-variant block mt-0.5">
                                        {t('pantry.totalItems')}
                                    </span>
                                </div>
                                <div className="bg-surface-container-lowest rounded-lg p-3 text-center shadow-sm">
                                    <span className="font-headline-lg text-headline-lg text-tertiary block">
                                        {metrics.expiringSoon}
                                    </span>
                                    <span className="font-label-sm text-label-sm text-on-surface-variant block mt-0.5">
                                        {t('pantry.expiringSoon')}
                                    </span>
                                </div>
                                <div className="bg-surface-container-lowest rounded-lg p-3 text-center shadow-sm">
                                    <span className="font-headline-lg text-headline-lg text-error block">
                                        {metrics.expired}
                                    </span>
                                    <span className="font-label-sm text-label-sm text-on-surface-variant block mt-0.5">
                                        {t('pantry.expired')}
                                    </span>
                                </div>
                            </div>
                        </div>
                    </div>

                    {/* Search Bar & Filter Chips */}
                    <div className="space-y-4 mb-8">
                        <div className="relative w-full">
                            <span className="absolute inset-y-0 left-0 pl-5 flex items-center pointer-events-none text-outline">
                                <span className="material-symbols-outlined text-[22px]">search</span>
                            </span>
                            <input
                                type="text"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                                placeholder={t('pantry.searchPlaceholder')}
                                className="w-full h-14 pl-14 pr-44 rounded-full bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md shadow-sm transition-all focus:outline-none focus:shadow-md"
                            />
                            <div className="absolute inset-y-0 right-2 flex items-center gap-2">
                                {searchQuery && (
                                    <button
                                        type="button"
                                        onClick={() => setSearchQuery('')}
                                        className="h-9 px-3 rounded-full text-on-surface-variant hover:bg-surface-container-high transition-colors font-label-sm text-label-sm flex items-center gap-1"
                                    >
                                        <span className="material-symbols-outlined text-[16px]">close</span>
                                        {t('pantry.clear')}
                                    </button>
                                )}
                                <button
                                    type="button"
                                    onClick={() => setShowAddModal(true)}
                                    className="h-10 px-5 rounded-full bg-primary text-on-primary font-label-md text-label-md shadow-sm hover:bg-primary-container transition-all flex items-center gap-1.5"
                                >
                                    <span className="material-symbols-outlined text-[18px]">add</span>
                                    <span>{t('pantry.addItem')}</span>
                                </button>
                            </div>
                        </div>

                        {/* Filter Chips */}
                        <div className="flex items-center gap-2 overflow-x-auto pb-1">
                            {[
                                { id: 'all', label: t('pantry.filterAll'), count: metrics.total },
                                { id: 'expiring', label: t('pantry.filterExpiring'), icon: 'warning', count: metrics.expiringSoon },
                                { id: 'expired', label: t('pantry.filterExpired'), count: metrics.expired },
                                { id: 'fresh', label: t('pantry.filterFresh') },
                            ].map((chip) => {
                                const isActive = activeFilter === chip.id;
                                return (
                                    <button
                                        key={chip.id}
                                        type="button"
                                        onClick={() => setActiveFilter(chip.id)}
                                        className={`h-9 px-4 rounded-full font-label-md text-label-md transition-all flex items-center gap-1.5 shadow-sm whitespace-nowrap ${
                                            isActive
                                                ? 'bg-on-surface text-surface'
                                                : 'bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container'
                                        }`}
                                    >
                                        {chip.icon && (
                                            <span className="material-symbols-outlined text-[16px]">{chip.icon}</span>
                                        )}
                                        <span>{chip.label}</span>
                                        {chip.count !== undefined && (
                                            <span
                                                className={`px-1.5 rounded-full font-label-sm text-label-sm ${
                                                    isActive ? 'bg-surface/20' : 'bg-surface-container'
                                                }`}
                                            >
                                                {chip.count}
                                            </span>
                                        )}
                                    </button>
                                );
                            })}
                        </div>
                    </div>

                    {/* Error Banner */}
                    {error && (
                        <div className="p-4 mb-6 bg-error-container text-on-error-container rounded-xl font-label-md flex items-center justify-between">
                            <span>{error}</span>
                            <button
                                type="button"
                                onClick={() => setError('')}
                                className="material-symbols-outlined text-[18px]"
                            >
                                close
                            </button>
                        </div>
                    )}

                    {/* Loading / Empty / Ingredient List */}
                    {isLoading ? (
                        <div className="py-16 text-center text-outline font-body-md">
                            {t('pantry.loading')}
                        </div>
                    ) : items.length === 0 ? (
                        <div className="py-16 text-center bg-surface-container-lowest rounded-xl shadow-sm">
                            <span className="material-symbols-outlined text-outline text-5xl mb-3 block">
                                inventory_2
                            </span>
                            <h3 className="font-headline-md text-headline-md text-on-surface">
                                {t('pantry.emptyTitle')}
                            </h3>
                            <p className="font-body-md text-body-md text-on-surface-variant mt-1">
                                {t('pantry.emptyText')}
                            </p>
                            <button
                                type="button"
                                onClick={() => setShowAddModal(true)}
                                className="mt-4 px-5 py-2.5 rounded-full bg-primary text-on-primary font-label-md text-label-md hover:bg-primary-container transition-all"
                            >
                                {t('pantry.addFirst')}
                            </button>
                        </div>
                    ) : filteredItems.length === 0 ? (
                        <div className="py-16 text-center bg-surface-container-lowest rounded-xl shadow-sm">
                            <span className="material-symbols-outlined text-outline text-5xl mb-3 block">
                                inventory_2
                            </span>
                            <h3 className="font-headline-md text-headline-md text-on-surface">
                                {t('pantry.noMatchTitle')}
                            </h3>
                            <p className="font-body-md text-body-md text-on-surface-variant mt-1">
                                {t('pantry.noMatchText')}
                            </p>
                            <button
                                type="button"
                                onClick={resetFilters}
                                className="mt-4 px-5 py-2.5 rounded-full bg-primary text-on-primary font-label-md text-label-md hover:bg-primary-container transition-all"
                            >
                                {t('pantry.showAll')}
                            </button>
                        </div>
                    ) : (
                        <div className="space-y-3.5">
                            {filteredItems.map((item) => {
                                const days = getDaysUntilExpiry(item.expiry_date);
                                const badge = getExpiryBadge(days, t);
                                const isEditing = editingId === item.id;
                                const step = getQuantityStep(editDraft.unit);

                                return (
                                    <div
                                        key={item.id}
                                        className={`group bg-surface-container-lowest rounded-xl shadow-sm hover:shadow-md transition-all duration-200 overflow-hidden ${
                                            isEditing ? 'ring-1 ring-primary/30' : ''
                                        }`}
                                    >
                                        <div className="p-4 sm:p-5 flex items-center justify-between gap-4">
                                            <div className="flex items-center gap-4 sm:gap-6 min-w-0">
                                                <div className="w-14 h-14 sm:w-16 sm:h-16 rounded-lg bg-surface-container flex-shrink-0 flex items-center justify-center text-primary">
                                                    <span className="material-symbols-outlined text-[28px]">
                                                        grocery
                                                    </span>
                                                </div>
                                                <div className="min-w-0">
                                                    {item.ingredient.is_custom && (
                                                        <span className="font-label-sm text-label-sm text-primary uppercase font-bold tracking-wider block">
                                                            {t('pantry.myIngredient')}
                                                        </span>
                                                    )}
                                                    <h2 className="font-headline-md text-headline-md text-on-surface tracking-tight truncate">
                                                        {item.ingredient.name}
                                                    </h2>
                                                    <div className="flex items-center gap-2 mt-1">
                                                        <span className="font-body-md text-body-md text-on-surface-variant font-medium">
                                                            {Number(item.quantity)} {unitLabel(item.unit)}
                                                        </span>
                                                        <span className="text-outline-variant">•</span>
                                                        <span className="font-body-sm text-body-sm text-on-surface-variant">
                                                            {item.expiry_date}
                                                        </span>
                                                    </div>
                                                </div>
                                            </div>

                                            <div className="flex flex-col items-end gap-2.5 flex-shrink-0">
                                                <span
                                                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-label-md text-label-md ${badge.classes}`}
                                                >
                                                    <span className="material-symbols-outlined text-[15px]">
                                                        {badge.icon}
                                                    </span>
                                                    <span>{badge.label}</span>
                                                </span>

                                                <div className="flex items-center gap-1.5">
                                                    <button
                                                        type="button"
                                                        aria-expanded={isEditing}
                                                        onClick={() => openEditDrawer(item)}
                                                        title={t('pantry.edit')}
                                                        className={`w-9 h-9 rounded-full transition-all flex items-center justify-center shadow-sm ${
                                                            isEditing
                                                                ? 'bg-primary text-on-primary'
                                                                : 'bg-surface-container-low text-on-surface hover:bg-surface-container hover:text-primary'
                                                        }`}
                                                    >
                                                        <span className="material-symbols-outlined text-[18px]">
                                                            edit
                                                        </span>
                                                    </button>
                                                    <button
                                                        type="button"
                                                        onClick={() => handleDelete(item.id)}
                                                        title={t('pantry.delete')}
                                                        className="w-9 h-9 rounded-full bg-surface-container-low text-on-surface-variant hover:bg-error-container hover:text-error transition-all flex items-center justify-center shadow-sm"
                                                    >
                                                        <span className="material-symbols-outlined text-[18px]">
                                                            delete
                                                        </span>
                                                    </button>
                                                </div>
                                            </div>
                                        </div>

                                        {/* Expandable Inline Edit Drawer */}
                                        {isEditing && (
                                            <div className="border-t border-outline-variant/30 bg-surface-container-low/60 px-4 sm:px-6 py-4">
                                                <div className="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-4">
                                                    <div className="flex flex-wrap items-center gap-4 sm:gap-6">
                                                        {/* Quantity Stepper */}
                                                        <div className="flex flex-col gap-1">
                                                            <label className="font-label-sm text-label-sm text-on-surface-variant uppercase font-semibold">
                                                                {t('pantry.quantity')}
                                                            </label>
                                                            <div className="inline-flex items-center bg-surface-container-lowest rounded-lg border border-outline-variant/50 p-1 shadow-sm">
                                                                <button
                                                                    type="button"
                                                                    onClick={() => adjustDraftQuantity(-step)}
                                                                    className="w-8 h-8 rounded flex items-center justify-center text-on-surface hover:bg-surface-container hover:text-primary transition-all"
                                                                >
                                                                    <span className="material-symbols-outlined text-[18px]">
                                                                        remove
                                                                    </span>
                                                                </button>
                                                                <div className="flex items-center px-2 gap-1">
                                                                    <input
                                                                        type="number"
                                                                        min="0.01"
                                                                        step="any"
                                                                        value={editDraft.quantity}
                                                                        
                                                                        onChange={(e) =>
                                                                            setEditDraft({
                                                                                ...editDraft,
                                                                                quantity: e.target.value === '' ? '' : Number(e.target.value),
                                                                            })
                                                                        }
                                                                        className="w-16 text-center font-headline-sm text-headline-sm text-on-surface font-semibold bg-transparent outline-none [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                                                                    />
                                                                    <span className="font-body-sm text-body-sm text-on-surface-variant select-none">
                                                                        {unitLabel(editDraft.unit)}
                                                                    </span>
                                                                </div>
                                                                <button
                                                                    type="button"
                                                                    onClick={() => adjustDraftQuantity(step)}
                                                                    className="w-8 h-8 rounded flex items-center justify-center text-on-surface hover:bg-surface-container hover:text-primary transition-all"
                                                                >
                                                                    <span className="material-symbols-outlined text-[18px]">
                                                                        add
                                                                    </span>
                                                                </button>
                                                            </div>
                                                        </div>

                                                        {/* Expiration Date Editor */}
                                                        <div className="flex flex-col gap-1">
                                                            <label className="font-label-sm text-label-sm text-on-surface-variant uppercase font-semibold">
                                                                {t('pantry.expirationDate')}
                                                            </label>
                                                            <div className="flex flex-wrap items-center gap-2">
                                                                <input
                                                                    type="date"
                                                                    value={editDraft.expiryDate}
                                                                    onChange={(e) =>
                                                                        setEditDraft({
                                                                            ...editDraft,
                                                                            expiryDate: e.target.value,
                                                                        })
                                                                    }
                                                                    className="h-10 px-3 rounded-lg bg-surface-container-lowest border border-outline-variant/50 text-on-surface font-body-sm text-body-sm shadow-sm focus:ring-2 focus:ring-primary focus:outline-none"
                                                                />
                                                                <div className="flex items-center gap-1">
                                                                    {[1, 3, 7].map((d) => (
                                                                        <button
                                                                            key={d}
                                                                            type="button"
                                                                            onClick={() => addDraftDays(d)}
                                                                            className="h-9 px-2.5 rounded-lg bg-surface-container-lowest hover:bg-surface-container text-on-surface text-label-sm font-label-sm border border-outline-variant/40 transition-colors shadow-sm"
                                                                        >
                                                                            {t('pantry.plusDays', { days: d })}
                                                                        </button>
                                                                    ))}
                                                                </div>
                                                            </div>
                                                        </div>
                                                    </div>

                                                    {/* Cancel & Save */}
                                                    <div className="flex items-center gap-2 self-end md:self-center">
                                                        <button
                                                            type="button"
                                                            onClick={() => setEditingId(null)}
                                                            className="h-10 px-4 rounded-full text-on-surface-variant hover:bg-surface-container font-label-md text-label-md transition-colors"
                                                        >
                                                            {t('common.cancel')}
                                                        </button>
                                                        <button
                                                            type="button"
                                                            onClick={() => handleSaveEdit(item)}
                                                            className="h-10 px-5 rounded-full bg-primary text-on-primary hover:bg-primary-container font-label-md text-label-md shadow-sm flex items-center gap-1.5 transition-all"
                                                        >
                                                            <span className="material-symbols-outlined text-[18px]">
                                                                check
                                                            </span>
                                                            <span>{t('pantry.done')}</span>
                                                        </button>
                                                    </div>
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>
            </main>

            {/* Add Item Modal */}
            {showAddModal && (
                <div className="fixed inset-0 z-50 bg-on-surface/40 backdrop-blur-xs flex items-center justify-center p-4">
                    <div className="w-full max-w-md bg-surface-container-lowest rounded-xl p-6 shadow-xl border border-outline-variant/40">
                        <div className="flex items-center justify-between mb-4">
                            <h2 className="font-headline-md text-headline-md text-on-surface">
                                {t('pantry.addTitle')}
                            </h2>
                            <button
                                type="button"
                                onClick={() => setShowAddModal(false)}
                                aria-label={t('common.close')}
                                className="w-8 h-8 rounded-full hover:bg-surface-container flex items-center justify-center text-on-surface-variant"
                            >
                                <span className="material-symbols-outlined text-[20px]">close</span>
                            </button>
                        </div>

                        <form onSubmit={handleAddSubmit} className="flex flex-col gap-4">
                            <div>
                                <label className="font-label-md text-label-md text-on-surface-variant">
                                    {t('pantry.ingredient')}
                                </label>
                                <input
                                    list="ingredients-list"
                                    required
                                    maxLength={100}
                                    value={formData.name}
                                    onChange={(e) => handleNameChange(e.target.value)}
                                    placeholder={t('pantry.ingredientPlaceholder')}
                                    className="w-full h-11 px-3 mt-1 bg-surface-container-low rounded-lg outline-none focus:ring-2 focus:ring-primary"
                                />
                                <datalist id="ingredients-list">
                                    {ingredientsCatalog.map((ing) => (
                                        <option
                                            key={ing.id}
                                            value={ing.name}
                                            label={ing.is_custom ? t('pantry.myIngredientOption') : undefined}
                                        />
                                    ))}
                                </datalist>
                                {formData.name.trim() && !findIngredient(formData.name) && (
                                    <p className="text-label-sm text-on-surface-variant mt-1">
                                        {t('pantry.newIngredient')}
                                    </p>
                                )}
                            </div>

                            <div className="flex gap-3">
                                <div className="flex-1">
                                    <label className="font-label-md text-label-md text-on-surface-variant">
                                        {t('pantry.quantity')}
                                    </label>
                                    <input
                                        type="number"
                                        min="0.01"
                                        step="any"
                                        required
                                        value={formData.quantity}
                                        onChange={(e) =>
                                            setFormData({ ...formData, quantity: e.target.value })
                                        }
                                        className="w-full h-11 px-3 mt-1 bg-surface-container-low rounded-lg outline-none focus:ring-2 focus:ring-primary"
                                    />
                                </div>
                                <div className="flex-1">
                                    <label className="font-label-md text-label-md text-on-surface-variant">
                                        {t('pantry.unit')}
                                    </label>
                                    <select
                                        value={formData.unit}
                                        onChange={(e) =>
                                            setFormData({ ...formData, unit: e.target.value })
                                        }
                                        className="w-full h-11 px-3 mt-1 bg-surface-container-low rounded-lg outline-none focus:ring-2 focus:ring-primary"
                                    >
                                        {[...new Set([...UNITS, formData.unit])].map((unit) => (
                                            <option key={unit} value={unit}>
                                                {unitLabel(unit)}
                                            </option>
                                        ))}
                                    </select>
                                </div>
                            </div>

                            <div>
                                <label className="font-label-md text-label-md text-on-surface-variant">
                                    {t('pantry.expiryDate')}
                                </label>
                                <input
                                    type="date"
                                    required
                                    value={formData.expiryDate}
                                    onChange={(e) =>
                                        setFormData({ ...formData, expiryDate: e.target.value })
                                    }
                                    className="w-full h-11 px-3 mt-1 bg-surface-container-low rounded-lg outline-none focus:ring-2 focus:ring-primary"
                                />
                            </div>

                            <div className="flex justify-end gap-2 mt-2">
                                <button
                                    type="button"
                                    onClick={() => setShowAddModal(false)}
                                    className="h-10 px-4 rounded-full text-on-surface-variant hover:bg-surface-container font-label-md text-label-md"
                                >
                                    {t('common.cancel')}
                                </button>
                                <button
                                    type="submit"
                                    disabled={isSaving}
                                    className="h-10 px-5 rounded-full bg-primary text-on-primary hover:bg-primary-container font-label-md text-label-md transition-colors disabled:opacity-60"
                                >
                                    {isSaving ? t('common.saving') : t('pantry.addToPantry')}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            )}
        </div>
    );
}