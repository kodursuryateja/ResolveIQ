import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../lib/auth";
import { LoginPage } from "./Login";

interface DemoAccount {
  email: string;
  name: string;
  role: string;
  title: string;
  organisation: string;
  password: string;
  demonstration: boolean;
}

function mockDemoAccounts(accounts: DemoAccount[] = []) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ accounts, organizations: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
}

function renderLogin() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("login screen", () => {
  it("presents the reference-aligned secure workspace entry point", async () => {
    mockDemoAccounts();
    renderLogin();

    expect(screen.getByText("ResolveIQ")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(screen.getByText("Sign in to your secure enterprise workspace.")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Register" })).toBeInTheDocument();
    expect(screen.getByLabelText("Work email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign in/ })).toBeInTheDocument();
    expect(screen.getByText("Secure enterprise workspace")).toBeInTheDocument();

    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });

  it("reveals demonstration accounts and fills the selected credentials", async () => {
    mockDemoAccounts([
      {
        email: "admin@resolveiq.demo",
        name: "Ava Mensah",
        role: "admin",
        title: "Head of IT Operations",
        organisation: "Northwind Retail",
        password: "ResolveIQ!2026",
        demonstration: true,
      },
    ]);
    renderLogin();

    const toggle = await screen.findByRole("button", { name: /Explore demonstration accounts/i });
    fireEvent.click(toggle);

    fireEvent.click(screen.getByRole("button", { name: /Ava Mensah/i }));
    expect(screen.getByLabelText("Work email")).toHaveValue("admin@resolveiq.demo");
    expect(screen.getByLabelText("Password")).toHaveValue("ResolveIQ!2026");
  });
});
