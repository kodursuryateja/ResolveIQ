import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NotificationPopup } from "./NotificationPopup";
import type { Notification } from "../lib/types";

const { authUser, authHas } = vi.hoisted(() => ({
  authUser: { id: "u-admin", name: "Ava Mensah", role: "admin", org_name: "Northwind Retail" },
  authHas: (permission: string) => permission === "notification:read",
}));

vi.mock("../lib/auth", () => ({
  useAuth: () => ({ user: authUser, has: authHas }),
}));

const approvalNotice: Notification = {
  id: "n-1",
  type: "approval_required",
  title: "Approval required - INC-2026-0007",
  body: "Checkout latency - an authorised administrator or approver in your organisation must approve.",
  link: "/investigations/abc123",
  approval_id: "a-1",
  request_id: "INC-2026-0007",
  request_title: "Checkout latency",
  decision: null,
  actor_name: null,
  decision_note: null,
  request_status: "awaiting_approval",
  read_at: null,
  created_at: new Date().toISOString(),
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockNotifications(rows: Notification[], unread = rows.length) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: unknown) => {
      const url = String(input);
      if (url.includes("/notifications/unread-count")) return jsonResponse({ unread });
      if (url.includes("unread_only=true")) return jsonResponse(rows);
      if (url.includes("/notifications/read-all")) return jsonResponse({ message: "Marked 1 notification as read" });
      return jsonResponse({});
    }),
  );
}

function renderPopup() {
  return render(
    <MemoryRouter>
      <NotificationPopup />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});

describe("notification pop-up", () => {
  it("pops out this account's unread notifications with their request id", async () => {
    mockNotifications([approvalNotice]);
    renderPopup();

    const dialog = await screen.findByRole("dialog", { name: /notifications? needs? your attention/i });
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveTextContent("Approval required - INC-2026-0007");
    expect(dialog).toHaveTextContent("INC-2026-0007");
    expect(dialog).toHaveTextContent("Ava Mensah");
    expect(within(dialog).getByRole("button", { name: "Open inbox" })).toBeInTheDocument();

    const urls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.map((call) => String(call[0]));
    expect(urls.some((url) => url.includes("/notifications?unread_only=true"))).toBe(true);
  });

  it("remembers a dismissal for the browser session", async () => {
    mockNotifications([approvalNotice]);
    renderPopup();

    const dialog = await screen.findByRole("dialog", { name: /notifications? needs? your attention/i });
    fireEvent.click(within(dialog).getByRole("button", { name: "Got it" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(sessionStorage.getItem("resolveiq.notifications.dismissed.u-admin")).toBe("1");
  });

  it("stays closed when the account has nothing unread", async () => {
    mockNotifications([], 0);
    renderPopup();

    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("marks every unread row read from the pop-up and closes it", async () => {
    mockNotifications([approvalNotice]);
    renderPopup();

    const dialog = await screen.findByRole("dialog", { name: /notifications? needs? your attention/i });
    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls;
    expect(calls.some((call) => String(call[0]).includes("/notifications/read-all"))).toBe(true);
  });
});
