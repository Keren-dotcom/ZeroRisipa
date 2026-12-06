import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { clearSession, hasValidToken } from './api/axiosClient';

import Login from './pages/Login';
import Register from './pages/Register';
import Pantry from './pages/Pantry';
import Recipes from './pages/Recipes';
import RecipeDetail from './pages/RecipeDetail';
import CookingHistory from './pages/CookingHistory';
import FavoriteRecipes from './pages/FavoriteRecipes';

function ProtectedRoute({ children }) {
    // No token, or an old expired one: log in again
    if (!hasValidToken()) {
        clearSession();
        return <Navigate to="/login" replace />;
    }
    return children;
}

export default function App() {
    return (
        <BrowserRouter>
            <Routes>
                {/* Public Routes */}
                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />

                {/* Protected Routes */}
                <Route
                    path="/pantry"
                    element={
                        <ProtectedRoute>
                            <Pantry />
                        </ProtectedRoute>
                    }
                />
                <Route
                    path="/recipes"
                    element={
                        <ProtectedRoute>
                            <Recipes />
                        </ProtectedRoute>
                    }
                />
                <Route
                    path="/recipes/:id"
                    element={
                        <ProtectedRoute>
                            <RecipeDetail />
                        </ProtectedRoute>
                    }
                />

                <Route
                    path="/cooking-history"
                    element={
                        <ProtectedRoute>
                            <CookingHistory />
                        </ProtectedRoute>
                    }
                />
                <Route
                    path="/favorite-recipes"
                    element={
                        <ProtectedRoute>
                            <FavoriteRecipes />
                        </ProtectedRoute>
                    }
                />

                {/* Fallback route */}
                <Route path="*" element={<Navigate to="/pantry" replace />} />
            </Routes>
        </BrowserRouter>
    );
}