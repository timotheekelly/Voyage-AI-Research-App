import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { setTransport } from "../api/client";
import { SettingsPage } from "../pages/SettingsPage";
import { Header } from "./layout/Header";
import { renderWithProviders } from "../test/utils";

function offline() {
  setTransport(async () => {
    throw new TypeError("offline");
  });
}

describe("API version selection", () => {
  it("shows V1 selected and the header indicator", () => {
    offline();
    renderWithProviders(<><Header onOpenMobileNav={() => undefined} /><SettingsPage /></>);
    expect(screen.getByRole("radio", { name: /V1\s*Foundations/ })).toBeChecked();
    expect(screen.getByText("API V1")).toBeInTheDocument();
  });

  it("greys out V2–V5: disabled, unselected and marked Coming soon", async () => {
    offline();
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    for (const name of [/V2\s*Hybrid/, /V3\s*Reranking/, /V4\s*Multi-Tenant/, /V5\s*Optimization/]) {
      const radio = screen.getByRole("radio", { name });
      expect(radio).toBeDisabled();
      expect(radio).toHaveAttribute("aria-disabled", "true");
      expect(radio).not.toBeChecked();
      await user.click(radio);
      expect(radio).not.toBeChecked();
    }
    expect(screen.getAllByText("Coming soon")).toHaveLength(4);
    expect(screen.getByRole("radio", { name: /V1\s*Foundations/ })).toBeChecked();
  });

  it("lists only /api/v1 routes", () => {
    offline();
    renderWithProviders(<SettingsPage />);
    expect(screen.getByText("/api/v1/chat")).toBeInTheDocument();
    expect(screen.queryByText(/\/api\/v[2-5]\//)).not.toBeInTheDocument();
  });
});
