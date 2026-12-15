import { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import axiosClient, { getErrorMessage } from '../api/axiosClient';
import groceries from '../assets/groceries.jpg';
import logo from '../assets/logo.png';
import LanguageSwitcher from '../components/LanguageSwitcher';
import useI18n from '../i18n/useI18n';

export default function Login() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const navigate = useNavigate();
  const { t } = useI18n();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setIsLoading(true);
    try {
      const response = await axiosClient.post('/auth/login', { email, password });
      localStorage.setItem('token', response.data.access_token);
      localStorage.setItem('userEmail', email);
      navigate('/pantry');
    } catch (err) {
      setError(getErrorMessage(err, t('login.failed')));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="bg-surface-container-lowest text-on-surface font-body-md text-body-md min-h-screen antialiased selection:bg-secondary-container selection:text-on-secondary-container">
      <LanguageSwitcher className="fixed top-4 right-4 z-10" />
      <main className="w-full min-h-screen flex flex-col justify-center items-center px-gutter-sm md:px-gutter py-4 bg-surface-container-lowest">
        <div className="flex flex-col w-full items-center justify-center">
          <div className="w-full max-w-4xl flex flex-col items-center">
            
            <div className="w-full flex justify-center items-end relative overflow-hidden h-36 md:h-44 select-none">
              <img alt={t('login.groceriesAlt')} className="w-full h-full object-contain object-bottom pointer-events-none transition-transform duration-700 hover:scale-[1.02]" src={groceries} />
              <div className="absolute inset-x-0 bottom-0 h-8 bg-gradient-to-t from-surface-container-lowest to-transparent pointer-events-none"></div>
            </div>
            
            <div className="w-full max-w-md flex flex-col items-center px-space-md md:px-0 pt-2 pb-4">
              <div className="flex flex-col items-center text-center mb-4">
                <div className="w-full max-w-[200px] flex justify-center mb-1">
                  <img alt="PantryZero - Zero Waste Pantry Optimizer" className="w-full max-h-20 object-contain" src={logo} />
                </div>
                <p className="font-body-sm text-body-sm text-[#1b4332] tracking-wide font-semibold">{t('login.tagline')}</p>
              </div>
              
              {error && <p className="text-red-600 mb-3 font-semibold">{error}</p>}
              
              <form className="w-full flex flex-col gap-3" onSubmit={handleSubmit}>
                <div className="flex flex-col gap-1">
                  <label className="font-label-md text-label-md text-on-surface flex items-center justify-between" htmlFor="email">
                    <span>{t('login.email')}</span>
                  </label>
                  <div className="relative flex items-center group">
                    <span className="material-symbols-outlined absolute left-4 text-outline pointer-events-none group-focus-within:text-primary transition-colors">mail</span>
                    <input className="w-full h-11 pl-12 pr-4 bg-surface-container-low rounded-lg font-body-md text-body-md text-on-surface placeholder:text-outline transition-all duration-200 outline-none focus:bg-surface-container-lowest focus:shadow-md" id="email" placeholder="name@example.com" required type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
                  </div>
                </div>
                
                <div className="flex flex-col gap-1">
                  <label className="font-label-md text-label-md text-on-surface" htmlFor="password">{t('login.password')}</label>
                  <div className="relative flex items-center group">
                    <span className="material-symbols-outlined absolute left-4 text-outline pointer-events-none group-focus-within:text-primary transition-colors">lock</span>
                    <input className="w-full h-11 pl-12 pr-12 bg-surface-container-low rounded-lg font-body-md text-body-md text-on-surface placeholder:text-outline transition-all duration-200 outline-none focus:bg-surface-container-lowest focus:shadow-md" id="password" placeholder="••••••••" required type={showPassword ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} />
                    <button aria-label={t('login.togglePassword')} className="absolute right-3.5 text-outline hover:text-on-surface p-1 rounded-full focus:outline-none transition-colors" onClick={() => setShowPassword(!showPassword)} type="button">
                      <span className="material-symbols-outlined text-headline-sm">{showPassword ? "visibility_off" : "visibility"}</span>
                    </button>
                  </div>
                </div>
                
                <button className="w-full h-11 mt-1 rounded-full bg-primary text-on-primary font-label-lg text-label-lg shadow-sm hover:bg-primary-container active:scale-[0.99] transition-all duration-200 flex items-center justify-center gap-space-xs group disabled:opacity-70" disabled={isLoading} type="submit">
                  {isLoading ? (
                    <>
                      <span className="material-symbols-outlined animate-spin text-headline-sm">progress_activity</span>
                      <span>{t('login.verifying')}</span>
                    </>
                  ) : (
                    <>
                      <span>{t('login.signIn')}</span>
                      <span className="material-symbols-outlined text-headline-sm transition-transform duration-200 group-hover:translate-x-1">arrow_forward</span>
                    </>
                  )}
                </button>
              </form>
              
              <div className="mt-4 flex items-center justify-center gap-space-xs text-center">
                <span className="font-body-sm text-body-sm text-on-surface-variant">{t('login.noAccount')}</span>
                <Link className="font-label-md text-label-md text-primary hover:text-primary-container font-semibold transition-colors focus:outline-none" to="/register">{t('login.signUp')}</Link>
              </div>
              
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
