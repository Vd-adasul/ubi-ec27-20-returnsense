import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Eye, EyeOff } from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { ApprovalStamp } from "../components/ApprovalStamp";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) {
    return <Navigate to="/dashboard" replace />;
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await login(email.trim(), password);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("That email and password don't match our records");
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Couldn't sign in right now. Try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-shell">
      <section className="login-left" aria-label="ReturnSense">
        <div>
          <div className="login-brand">
            <BrandMark size={26} tone="canvas" />
            <span className="login-wordmark">ReturnSense</span>
          </div>
          <p className="login-tagline">Root-cause evidence for every return</p>
        </div>

        <div className="login-stamp-wrap" aria-hidden="true">
          <div className="login-stamp-position">
            <ApprovalStamp variant="watermark" size={260} />
          </div>
        </div>
      </section>

      <section className="login-right">
        <div className="login-form-col">
          <h1 className="login-heading">Sign in</h1>
          <p className="login-desc">
            Access returns attribution, seller evidence, and notice approvals.
          </p>

          <form onSubmit={handleSubmit} noValidate>
            <div className="login-field">
              <label className="field-label" htmlFor="login-email">
                Email
              </label>
              <input
                id="login-email"
                type="email"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                required
              />
            </div>

            <div className="login-field">
              <label className="field-label" htmlFor="login-password">
                Password
              </label>
              <div className="password-wrap">
                <input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  className="input"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? "login-error-msg" : undefined}
                />
                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? (
                    <EyeOff size={16} aria-hidden="true" />
                  ) : (
                    <Eye size={16} aria-hidden="true" />
                  )}
                </button>
              </div>
              {error ? (
                <p id="login-error-msg" className="login-error" role="alert">
                  {error}
                </p>
              ) : null}
            </div>

            <button
              type="submit"
              className="btn btn-ink btn-lg"
              style={{ width: "100%", marginTop: 8 }}
              disabled={loading || !email.trim() || !password}
            >
              {loading ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
