import { useCallback, useEffect, useState } from "react";
import {
  deletePushSubscription,
  fetchPushConfig,
  fetchPushPreferences,
  fetchPushSubscriptions,
  formatUserFacingError,
  registerPushSubscription,
  updatePushPreferences,
  type NotificationPreferences,
  type PushConfig,
  type PushSubscriptionSummary,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { AlertIcon, BellIcon, CheckCircleIcon } from "../ui/Icons";

export interface NotificationSettingsCardProps {
  matchId: string;
  onOpenAuth: () => void;
}

const DEFAULT_PREFS: NotificationPreferences = {
  enabled: true,
  wickets: true,
  inningsComplete: true,
  matchComplete: true,
  mutedMatches: [],
};

function urlBase64ToUint8Array(base64String: string): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = window.atob(base64);
  const buffer = new ArrayBuffer(raw.length);
  const out = new Uint8Array(buffer);
  for (let i = 0; i < raw.length; i += 1) {
    out[i] = raw.charCodeAt(i);
  }
  return out;
}

export function NotificationSettingsCard({ matchId, onOpenAuth }: NotificationSettingsCardProps) {
  const { token, user } = useAuth();
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [prefs, setPrefs] = useState<NotificationPreferences>(DEFAULT_PREFS);
  const [subs, setSubs] = useState<PushSubscriptionSummary[]>([]);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(() => {
    if (typeof window === "undefined" || !("Notification" in window) || !("serviceWorker" in navigator)) {
      return "unsupported";
    }
    return Notification.permission;
  });
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchPushConfig(controller.signal)
      .then((cfg) => {
        if (!controller.signal.aborted) setConfig(cfg);
      })
      .catch(() => {
        if (!controller.signal.aborted) setConfig({ enabled: false, vapidPublicKey: null });
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!token) {
      setSubs([]);
      return;
    }
    const controller = new AbortController();
    void Promise.all([
      fetchPushPreferences(token, controller.signal),
      fetchPushSubscriptions(token, controller.signal),
    ])
      .then(([p, s]) => {
        if (!controller.signal.aborted) {
          setPrefs(p);
          setSubs(s);
        }
      })
      .catch(() => {
        // Keep defaults quietly until user interacts.
      });
    return () => controller.abort();
  }, [token]);

  const handleEnable = useCallback(async () => {
    if (!token) {
      onOpenAuth();
      return;
    }
    setErrorMsg(null);
    setStatusMsg(null);
    if (permission === "unsupported") {
      setErrorMsg("This browser does not support Web Push notifications.");
      return;
    }
    if (!config?.enabled || !config.vapidPublicKey) {
      setErrorMsg("Push notifications are currently disabled on this server.");
      return;
    }
    setBusy(true);
    try {
      const nextPerm = await Notification.requestPermission();
      setPermission(nextPerm);
      if (nextPerm !== "granted") {
        setErrorMsg("Notification permission was not granted.");
        return;
      }
      const reg = await navigator.serviceWorker.ready;
      const pushSub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(config.vapidPublicKey),
      });
      const json = pushSub.toJSON();
      if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
        throw new Error("Incomplete push subscription returned by browser.");
      }
      const saved = await registerPushSubscription(token, {
        endpoint: json.endpoint,
        keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
      });
      setSubs((prev) => [saved, ...prev.filter((x) => x.id !== saved.id)]);
      setStatusMsg("Match alerts enabled for this device.");
    } catch (err) {
      setErrorMsg(formatUserFacingError(err, "Unable to enable push notifications."));
    } finally {
      setBusy(false);
    }
  }, [token, onOpenAuth, permission, config]);

  const handleUnsubscribe = useCallback(
    async (subId: string) => {
      if (!token) return;
      setBusy(true);
      setErrorMsg(null);
      setStatusMsg(null);
      try {
        await deletePushSubscription(token, subId);
        setSubs((prev) => prev.filter((x) => x.id !== subId));
        setStatusMsg("Subscription removed.");
      } catch (err) {
        setErrorMsg(formatUserFacingError(err, "Unable to remove subscription."));
      } finally {
        setBusy(false);
      }
    },
    [token],
  );

  const togglePref = useCallback(
    async (patch: Partial<NotificationPreferences>) => {
      if (!token) return;
      const next = { ...prefs, ...patch };
      setErrorMsg(null);
      setBusy(true);
      try {
        const saved = await updatePushPreferences(token, next);
        setPrefs(saved);
      } catch (err) {
        setErrorMsg(formatUserFacingError(err, "Unable to save notification preferences."));
      } finally {
        setBusy(false);
      }
    },
    [token, prefs],
  );

  const isMatchMuted = prefs.mutedMatches.includes(matchId);
  const serverPushEnabled = config?.enabled === true;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <BellIcon className="h-5 w-5 text-[var(--kb-accent-primary)] shrink-0" />
            <h3 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
              Match Alerts
            </h3>
            {serverPushEnabled ? (
              <Badge variant={subs.length > 0 ? "success" : "completed"}>
                {subs.length > 0 ? "On" : "Off"}
              </Badge>
            ) : (
              <Badge variant="upcoming">Coming Soon</Badge>
            )}
          </div>
          <p className="mt-1 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            {serverPushEnabled
              ? "Get instant alerts for wickets, innings breaks, and match finishes."
              : "Live wicket, innings break, and match finish alerts are coming soon."}
          </p>
        </div>
      </div>

      {!serverPushEnabled ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-3 text-[var(--kb-text-xs)] text-[var(--kb-text-secondary)]">
            <span>
              Notifications coming soon. You will be able to opt in to match alerts right here.
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 text-[var(--kb-text-xs)]">
            {(
              [
                "All Alerts",
                "Wickets",
                "Innings End",
                "Match End",
              ] as const
            ).map((label) => (
              <div
                key={label}
                aria-disabled="true"
                className="flex items-center gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)]/60 px-3 py-2 text-[var(--kb-text-muted)] opacity-75"
              >
                <span className="h-2 w-2 rounded-full bg-[var(--kb-border-strong)]" aria-hidden="true" />
                <span>{label}</span>
              </div>
            ))}
          </div>
        </div>
      ) : !user ? (
        <div className="flex flex-col items-start justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] p-3.5 sm:flex-row sm:items-center">
          <p className="text-[var(--kb-text-xs)] text-[var(--kb-text-secondary)]">
            Sign in to turn on match alerts for this match.
          </p>
          <Button variant="secondary" size="sm" onClick={onOpenAuth} className="whitespace-nowrap shrink-0">
            Sign in for alerts
          </Button>
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-2.5 text-[var(--kb-text-xs)]">
            <span className="text-[var(--kb-text-secondary)]">
              {permission === "denied"
                ? "Notifications are blocked in your browser settings."
                : permission === "unsupported"
                  ? "This browser does not support push alerts."
                  : subs.length > 0
                    ? "Alerts are active on this device."
                    : "Choose which match moments notify you."}
            </span>
            <div className="flex items-center gap-2">
              {subs.length > 0 ? (
                <Button
                  variant="outline"
                  size="sm"
                  loading={busy}
                  onClick={() => void handleUnsubscribe(subs[0].id)}
                >
                  Unsubscribe
                </Button>
              ) : (
                <Button
                  variant="primary"
                  size="sm"
                  loading={busy}
                  disabled={permission === "denied" || permission === "unsupported"}
                  onClick={() => void handleEnable()}
                >
                  Enable Match Alerts
                </Button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 text-[var(--kb-text-xs)]">
            {(
              [
                ["enabled", "All Alerts"],
                ["wickets", "Wickets"],
                ["inningsComplete", "Innings End"],
                ["matchComplete", "Match End"],
              ] as const
            ).map(([key, label]) => (
              <label
                key={key}
                className="flex cursor-pointer items-center gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3 py-2 text-[var(--kb-text-secondary)]"
              >
                <input
                  type="checkbox"
                  checked={prefs[key]}
                  disabled={busy}
                  onChange={(e) => void togglePref({ [key]: e.target.checked })}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-[var(--kb-text-xs)] text-[var(--kb-text-secondary)]">
            <input
              type="checkbox"
              checked={isMatchMuted}
              disabled={busy}
              onChange={(e) => {
                const nextMuted = e.target.checked
                  ? Array.from(new Set([...prefs.mutedMatches, matchId]))
                  : prefs.mutedMatches.filter((m) => m !== matchId);
                void togglePref({ mutedMatches: nextMuted });
              }}
            />
            <span>Mute alerts for this match ({matchId})</span>
          </label>
        </div>
      )}

      {statusMsg && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-success-border)] bg-[var(--kb-success-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-success)]"
        >
          <CheckCircleIcon className="h-4 w-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3 py-2 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{errorMsg}</span>
        </div>
      )}
    </Card>
  );
}
