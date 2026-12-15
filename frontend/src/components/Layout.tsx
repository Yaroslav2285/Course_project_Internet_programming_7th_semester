/**
 * Общая оболочка страниц авторизованного пользователя с верхней панелью навигации.
 */

import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div>
      <header className="topbar">
        <Link to="/projects" className="topbar-brand">
          Legacy Refactor ML
        </Link>
        {user && (
          <div className="topbar-actions">
            <Link to="/projects" style={{ color: "#e2e8f0" }}>
              Мои проекты
            </Link>
            <span style={{ color: "#94a3b8" }}>{user.email}</span>
            <button type="button" className="btn btn-secondary" onClick={handleLogout}>
              Выйти
            </button>
          </div>
        )}
      </header>
      <main className="container">{children}</main>
    </div>
  );
};
