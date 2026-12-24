import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { cn } from "../../lib/cn";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";
import { AlertIcon, CloseIcon } from "../ui/Icons";

export type AuthModalMode = "login" | "signup";

export interface AuthModalProps {
  open: boolean;
  initialMode?: AuthModalMode;
  onClose: () => void;
}

export function AuthModal({ open, initialMode = "login", onClose }: AuthModalProps) {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<AuthModalMode>(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const titleId = useId();
  const emailId = useId();
  const nameId = useId();
  const passwordId = useId();
  const emailInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setMode(initialMode);
      setError(null);
      window.setTimeout(() => emailInputRef.current?.focus(), 0);
    }
  }, [open, initialMode]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const switchMode = (next: AuthModalMode) => {
    setMode(next);
    setError(null);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    const trimmedName = name.trim();

    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (mode === "signup") {
      if (trimmedName.length < 1) {
        setError("Display name is required.");
        return;
      }
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
    } else if (password.length < 1) {
      setError("Please enter your password.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(trimmedEmail, password);
      } else {
        await signup(trimmedEmail, password, trimmedName);
      }
      setPassword("");
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        if (mode === "login" && err.status === 401) {
          setError("Invalid email or password.");
        } else if (mode === "signup" && err.status === 409) {
          setError("An account with this email already exists.");
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to reach the authentication service. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-md rounded-[var(--kb-radius-lg)] border border-[var(--kb-border-strong)] bg-[var(--kb-surface)] p-6 shadow-[var(--kb-shadow-md)]"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id={titleId}
              className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]"
            >
              {mode === "login" ? "Sign in to Krikbuzz Live" : "Create your fan account"}
            </h2>
            <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              Predict upcoming overs, climb the leaderboard, and join match chat.
            </p>
          </div>
          <IconButton label="Close authentication dialog" onClick={onClose}>
            <CloseIcon className="h-5 w-5" />
          </IconButton>
        </div>

        <div
          role="tablist"
          aria-label="Authentication mode"
          className="mt-5 grid grid-cols-2 gap-1 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-1"
        >
          {(["login", "signup"] as const).map((tab) => {
            const active = mode === tab;
            return (
              <button
                key={tab}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => switchMode(tab)}
                className={cn(
                  "min-h-9 rounded-[var(--kb-radius-sm)] px-3 text-[var(--kb-text-sm)] font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-[var(--kb-surface-elevated)] text-[var(--kb-text-primary)]"
                    : "text-[var(--kb-text-muted)] hover:text-[var(--kb-text-primary)]",
                )}
              >
                {tab === "login" ? "Sign In" : "Create Account"}
              </button>
            );
          })}
        </div>

        <form onSubmit={handleSubmit} className="mt-5 flex flex-col gap-4" noValidate>
          {mode === "signup" && (
            <div className="flex flex-col gap-1.5">
              <label
                htmlFor={nameId}
                className="text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]"
              >
                Display Name
              </label>
              <input
                id={nameId}
                type="text"
                autoComplete="name"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Aarav"
                className="min-h-11 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)]"
                required
              />
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor={emailId}
              className="text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]"
            >
              Email Address
            </label>
            <input
              ref={emailInputRef}
              id={emailId}
              type="email"
              autoComplete="email"
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="fan@example.com"
              className="min-h-11 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)]"
              required
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor={passwordId}
              className="text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-secondary)]"
            >
              Password
            </label>
            <input
              id={passwordId}
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={mode === "signup" ? 8 : 1}
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "signup" ? "At least 8 characters" : "Enter your password"}
              className="min-h-11 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)] placeholder:text-[var(--kb-text-muted)]"
              required
            />
          </div>

          {error && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
            >
              <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button variant="ghost" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={submitting}>
              {mode === "login" ? "Sign In" : "Create Account"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
