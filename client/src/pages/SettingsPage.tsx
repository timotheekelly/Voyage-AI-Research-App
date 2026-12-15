import { RotateCw } from "lucide-react";
import { ApiVersionSelector } from "../components/settings/ApiVersionSelector";
import { buttonSecondary } from "../components/common/styles";
import { API_PREFIX, EXPECTED_ENDPOINTS, getApiBaseUrl, getHealthPath } from "../config/apiVersions";
import { useConnection } from "../context/ConnectionContext";

const STATUS_TEXT = { checking: "Checking…", connected: "Connected", unavailable: "Unavailable" } as const;

export function SettingsPage() {
  const { status, retry, mockMode } = useConnection();
  const healthPath = getHealthPath();

  return (
    <div className="mx-auto h-full w-full max-w-3xl space-y-10 overflow-y-auto px-4 py-8 sm:px-8">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Settings</h1>
      </div>

      <ApiVersionSelector />

      <section aria-labelledby="connection-heading" className="space-y-3">
        <h2 id="connection-heading" className="text-base font-semibold">
          Connection
        </h2>
        <dl className="divide-y divide-line rounded-lg border border-line bg-surface text-sm">
          {[
            ["Mode", mockMode ? "Demo Mode (sample data, no backend calls)" : "Live API"],
            ["Base URL", mockMode ? "— (mock transport)" : getApiBaseUrl()],
            ["Status", STATUS_TEXT[status]],
            ["Health endpoint", healthPath ?? "Not configured: status is derived from API requests"],
            ["Active routes", `${API_PREFIX}/…`],
          ].map(([k, v]) => (
            <div key={k} className="flex flex-wrap justify-between gap-2 px-3.5 py-2.5">
              <dt className="text-muted">{k}</dt>
              <dd className="font-mono text-xs break-all">{v}</dd>
            </div>
          ))}
        </dl>
        <button type="button" className={buttonSecondary} onClick={retry}>
          <RotateCw className="h-3.5 w-3.5" aria-hidden="true" /> Check connection
        </button>

        <details className="rounded-lg border border-line bg-surface">
          <summary className="cursor-pointer px-3.5 py-2.5 text-sm font-medium">Expected endpoints</summary>
          <ul className="divide-y divide-line border-t border-line text-xs">
            {EXPECTED_ENDPOINTS.map((e) => (
              <li key={`${e.method}${e.path}`} className="flex items-baseline gap-3 px-3.5 py-2">
                <span className="w-14 shrink-0 font-mono font-semibold text-accent-strong">{e.method}</span>
                <span className="font-mono break-all">{e.path}</span>
                <span className="ml-auto hidden text-muted sm:inline">{e.purpose}</span>
              </li>
            ))}
          </ul>
        </details>
      </section>
    </div>
  );
}
