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
    vi.fn(async (input: unknown) => {
      const url = String(input);
      if (url.includes("/auth/job-titles")) {
        return new Response(JSON.stringify({ groups: [], titles: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/health")) {
        return new Response(JSON.stringify({ status: "ok", version: "6.1.3" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ accounts, organizations: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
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

    // The transfer is visible: the chooser collapses and a confirmation names
    // the account whose credentials are now in the form.
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(await screen.findByRole("status")).toHaveTextContent(/Ava Mensah.*credentials are filled in/i);
  });

  it("explains a weak password instead of sending an opaque request", async () => {
    mockDemoAccounts();
    renderLogin();

    fireEvent.click(screen.getByRole("tab", { name: "Register" }));
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Surya Teja" } });
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "surya@gmail.com" } });
    fireEvent.change(screen.getByLabelText(/^Password/, { selector: "input" }), { target: { value: "Surya@1" } });

    // The live policy explains exactly why this 7-character password fails.
    expect(screen.getByText("At least 8 characters")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/needs work/i);

    fireEvent.click(screen.getByRole("button", { name: /Create business account/i }));

    expect(await screen.findByText(/please correct the highlighted fields/i)).toBeInTheDocument();
    expect(screen.getByText(/password needs at least 8 characters/i)).toBeInTheDocument();

    const registerCalls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.filter((call) =>
      String(call[0]).includes("/auth/register"),
    );
    expect(registerCalls).toHaveLength(0);
  });

  it("shows a strong password score once the policy is met", () => {
    mockDemoAccounts();
    renderLogin();

    fireEvent.click(screen.getByRole("tab", { name: "Register" }));
    // Exactly the new minimum length, with upper, lower and digit, is strong.
    fireEvent.change(screen.getByLabelText(/^Password/, { selector: "input" }), { target: { value: "Abcdef1!" } });

    expect(screen.getByRole("status")).toHaveTextContent(/strong/i);
  });

  it("suggests a policy-compliant password", () => {
    mockDemoAccounts();
    renderLogin();

    fireEvent.click(screen.getByRole("tab", { name: "Register" }));
    fireEvent.click(screen.getByRole("button", { name: /Suggest strong password/i }));

    const value = (screen.getByLabelText(/^Password/, { selector: "input" }) as HTMLInputElement).value;
    expect(value.length).toBeGreaterThanOrEqual(10);
    expect(value).toMatch(/[A-Z]/);
    expect(value).toMatch(/[a-z]/);
    expect(value).toMatch(/\d/);
    expect(screen.getByRole("status")).toHaveTextContent(/strong/i);
  });
});
