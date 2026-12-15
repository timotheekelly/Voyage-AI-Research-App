import { API_VERSION_INFO } from "../../config/apiVersions";

/** Only V1 is implemented. The later versions are listed so the roadmap is visible, but cannot be selected. */
export function ApiVersionSelector() {
  return (
    <fieldset>
      <legend className="text-base font-semibold">API version</legend>
      <p className="mt-1 mb-4 text-sm text-muted">Each tutorial part adds retrieval capabilities. Only V1 is available so far.</p>
      <div className="grid gap-2.5 sm:grid-cols-2" role="radiogroup" aria-label="API version">
        {API_VERSION_INFO.map((v) => (
          <label
            key={v.id}
            className={`relative flex gap-3 rounded-lg border p-3.5 ${
              v.available
                ? "border-accent bg-accent-soft/50"
                : "cursor-not-allowed border-line bg-sidebar/60 text-muted opacity-60"
            }`}
          >
            <input
              type="radio"
              name="api-version"
              value={v.id}
              checked={v.available}
              disabled={!v.available}
              aria-disabled={!v.available}
              readOnly
              className="mt-1 h-4 w-4 shrink-0 accent-[#426B55]"
            />
            <span className="min-w-0">
              <span className="flex items-baseline gap-2">
                <span className="text-xs font-semibold text-accent-strong">{v.label}</span>
                <span className="text-sm font-medium">{v.name}</span>
                {!v.available && (
                  <span className="rounded-full border border-line px-1.5 py-px text-[10px] font-medium">Coming soon</span>
                )}
              </span>
              <span className="mt-0.5 block text-xs font-medium text-ink/80">{v.capability}</span>
              <span className="mt-1 block text-xs text-muted">{v.description}</span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
