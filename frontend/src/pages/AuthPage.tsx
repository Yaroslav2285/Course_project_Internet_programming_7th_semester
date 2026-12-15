/**
 * Страница входа и регистрации пользователя с клиентской и серверной валидацией.
 */

import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";

interface AuthPageProps {
  mode: "login" | "register";
}

export const AuthPage: React.FC<AuthPageProps> = ({ mode }) => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const { loginWithToken } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === "register" && password.length < 8) {
      setError("Пароль должен содержать не менее 8 символов.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "register") {
        await api.register(email.trim(), password);
      }
      const tokenRes = await api.login(email.trim(), password);
      await loginWithToken(tokenRes.access_token);
      navigate("/projects");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка авторизации.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-wrapper">
      <div className="card">
        <h2 style={{ marginTop: 0 }}>
          {mode === "login" ? "Вход в систему" : "Регистрация"}
        </h2>
        <p style={{ color: "var(--muted)", fontSize: 14 }}>
          Система автоматического рефакторинга legacy-кода (Python + ML)
        </p>

        {error && <div className="alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="email">Электронная почта</label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@tulsu.ru"
            />
          </div>

          <div className="form-group">
            <label htmlFor="password">Пароль</label>
            <input
              id="password"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Минимум 8 символов"
            />
          </div>

          <button type="submit" className="btn" style={{ width: "100%" }} disabled={submitting}>
            {submitting
              ? "Выполняется..."
              : mode === "login"
                ? "Войти"
                : "Зарегистрироваться"}
          </button>
        </form>

        <p style={{ marginTop: 16, fontSize: 14, textAlign: "center" }}>
          {mode === "login" ? (
            <>
              Нет аккаунта? <Link to="/register">Зарегистрироваться</Link>
            </>
          ) : (
            <>
              Уже есть аккаунт? <Link to="/login">Войти</Link>
            </>
          )}
        </p>
      </div>
    </div>
  );
};
