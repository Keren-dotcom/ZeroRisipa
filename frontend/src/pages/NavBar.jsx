import { useState, useRef, useEffect } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import axiosClient, { clearSession } from '../api/axiosClient';
import logo from '../assets/logo.png';
import LanguageSwitcher from '../components/LanguageSwitcher';
import useI18n from '../i18n/useI18n';

const linkClass = ({ isActive }) =>
    `px-space-md py-space-sm rounded-full font-label-md transition-colors ${
        isActive ? 'bg-primary text-on-primary' : 'text-on-surface hover:bg-surface-variant'
    }`;

export default function NavBar() {
    const navigate = useNavigate();
    const { t } = useI18n();
    const [userEmail, setUserEmail] = useState(() => localStorage.getItem('userEmail') || '');
    const [menuOpen, setMenuOpen] = useState(false);

    // Older logins did not save the email: ask the backend who is logged in
    useEffect(() => {
        if (userEmail) return;
        let cancelled = false;
        axiosClient.get('/auth/me')
            .then((res) => {
                if (cancelled) return;
                localStorage.setItem('userEmail', res.data.email);
                setUserEmail(res.data.email);
            })
            .catch(() => {});
        return () => { cancelled = true; };
    }, [userEmail]);

    const handleLogout = () => {
        clearSession();
        setMenuOpen(false);
        navigate('/login', { replace: true });
    };
    const dropdownRef = useRef(null);

    useEffect(() => {
        const handleClickOutside = (e) => {
            if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
                setMenuOpen(false);
            }
        };

        const handleKeyDown = (e) => {
            if (e.key === 'Escape') {
                setMenuOpen(false);
            }
        };

        document.addEventListener('mousedown', handleClickOutside);
        document.addEventListener('keydown', handleKeyDown);
        return () => {
            document.removeEventListener('mousedown', handleClickOutside);
            document.removeEventListener('keydown', handleKeyDown);
        };
    }, []);

    return (
        <nav className="grid grid-cols-[1fr_auto_1fr] items-center px-gutter-sm md:px-gutter py-space-sm bg-surface-container-lowest border-b border-outline-variant">
            <Link to="/recipes" className="flex items-center gap-space-sm font-headline-sm text-on-surface">
                <img src={logo} alt="PantryZero logo" className="w-9 h-9 rounded-full object-cover" />
                <span className="hidden sm:inline">PantryZero</span>
            </Link>

            <div className="flex gap-space-xs">
                <NavLink to="/pantry" className={linkClass}>{t('nav.pantry')}</NavLink>
                <NavLink to="/recipes" className={linkClass}>{t('nav.recipes')}</NavLink>
            </div>

            <div className="relative flex items-center gap-space-sm justify-self-end" ref={dropdownRef}>
                <LanguageSwitcher className="hidden sm:inline-flex" />
                <button
                    type="button"
                    aria-label={t('nav.profileMenu')}
                    aria-expanded={menuOpen}
                    aria-haspopup="true"
                    title={t('nav.profileMenu')}
                    onClick={() => setMenuOpen((prev) => !prev)}
                    className="w-9 h-9 rounded-full bg-primary flex items-center justify-center text-on-primary hover:bg-primary-container focus:outline-none focus:ring-2 focus:ring-primary shadow-sm transition-all duration-200 cursor-pointer"
                >
                    <span className="material-symbols-outlined text-[20px]">person</span>
                </button>

                {menuOpen && (
                    <div className="absolute right-0 top-full mt-2 w-56 bg-surface-container-lowest rounded-xl shadow-lg border border-outline-variant/40 py-2 z-50 transition-all duration-200">
                        <div className="px-4 py-2 border-b border-outline-variant/30 mb-1">
                            <p className="font-label-md text-label-md text-on-surface font-semibold truncate">
                                {t('nav.myAccount')}
                            </p>
                            <p className="font-body-sm text-body-sm text-on-surface-variant truncate">
                                {userEmail}
                            </p>
                        </div>

                        <div className="sm:hidden px-4 py-2 border-b border-outline-variant/30 mb-1">
                            <LanguageSwitcher />
                        </div>

                        <Link
                            to="/cooking-history"
                            onClick={() => setMenuOpen(false)}
                            className="flex items-center gap-3 px-4 py-2.5 text-on-surface hover:bg-surface-container-low transition-colors duration-150 font-label-md text-label-md group"
                        >
                            <span className="material-symbols-outlined text-primary text-[20px] group-hover:scale-105 transition-transform">
                                history
                            </span>
                            <span>{t('nav.cookingHistory')}</span>
                        </Link>

                        <Link
                            to="/favorite-recipes"
                            onClick={() => setMenuOpen(false)}
                            className="flex items-center gap-3 px-4 py-2.5 text-on-surface hover:bg-surface-container-low transition-colors duration-150 font-label-md text-label-md group"
                        >
                            <span className="material-symbols-outlined text-tertiary text-[20px] group-hover:scale-105 transition-transform">
                                favorite
                            </span>
                            <span>{t('nav.favoriteRecipes')}</span>
                        </Link>

                        <button
                            type="button"
                            onClick={handleLogout}
                            className="w-full flex items-center gap-3 px-4 py-2.5 mt-1 border-t border-outline-variant/30 text-error hover:bg-surface-container-low transition-colors duration-150 font-label-md text-label-md text-left"
                        >
                            <span className="material-symbols-outlined text-[20px]">logout</span>
                            <span>{t('nav.logout')}</span>
                        </button>
                    </div>
                )}
            </div>
        </nav>
    );
}