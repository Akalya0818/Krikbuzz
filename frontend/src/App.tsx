import { useEffect, useState } from "react";
import { clientEnv } from "./lib/env";

type HealthState =
  | { status: "checking" }
  | { status: "ok" }
  | { status: "error"; message: string };

export function App() {
  const [health, setHealth] = useState<HealthState>({ status: "checking" });

  useEffect(() => {
    const controller = new AbortController();

    async function checkHealth() {
      try {
        const res = await fetch(`${clientEnv.apiUrl}/api/health`, {
          signal: controller.signal,
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        const data: unknown = await res.json();
        if (
          typeof data === "object" &&
          data !== null &&
          "status" in data &&
          (data as { status: unknown }).status === "ok"
        ) {
          setHealth({ status: "ok" });
        } else {
          setHealth({ status: "error", message: "Unexpected health payload" });
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setHealth({
            status: "error",
            message: err instanceof Error ? err.message : "Backend unreachable",
          });
        }
      }
    }

    void checkHealth();
    return () => controller.abort();
  }, []);

  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <section className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-lg">
        <h1 className="text-2xl font-semibold tracking-tight text-emerald-400">
          Krikbuzz Live
        </h1>
        <p className="mt-2 text-sm text-slate-400">
          Foundation scaffold (Module 01). Full match centre interface begins in Module 14.
        </p>

        <div className="mt-5 rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm">
          <div className="flex items-center justify-between gap-4">
            <span className="text-slate-400">Backend API</span>
            <span className="font-mono text-xs text-slate-300 truncate">{clientEnv.apiUrl}</span>
          </div>
          <div className="mt-2 flex items-center justify-between gap-4">
            <span className="text-slate-400">Health Check</span>
            {health.status === "checking" && (
              <span className="text-amber-300">Checking...</span>
            )}
            {health.status === "ok" && (
              <span className="font-medium text-emerald-400">ok</span>
            )}
            {health.status === "error" && (
              <span className="text-rose-400">Unavailable ({health.message})</span>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}

export default App;
