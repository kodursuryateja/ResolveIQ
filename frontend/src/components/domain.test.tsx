import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LifecycleBadge, ResolutionBadge, RoleBadge, SeverityBadge, StatusBadge, roleLabel } from "./domain";
import { EmptyState } from "./ui/primitives";

describe("domain badges", () => {
  it("renders a workflow status label", () => {
    render(<StatusBadge status="awaiting_approval" />);
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
  });

  it("renders the persisted lifecycle states", () => {
    render(<LifecycleBadge status="awaiting_customer" />);
    expect(screen.getByText("Awaiting customer")).toBeInTheDocument();
    render(<LifecycleBadge status="escalated" />);
    expect(screen.getByText("Escalated")).toBeInTheDocument();
  });

  it("renders the five product roles", () => {
    render(<RoleBadge role="vendor" />);
    expect(screen.getByText("Vendor")).toBeInTheDocument();
    expect(roleLabel("customer")).toBe("Business user");
    expect(roleLabel("approver")).toBe("Approver");
  });

  it("renders severity and never claims resolution for demo execution", () => {
    render(<SeverityBadge severity="critical" />);
    expect(screen.getByText("critical")).toBeInTheDocument();

    render(<ResolutionBadge status="demo_execution_unverified" />);
    expect(screen.getByText("Demo execution · unverified")).toBeInTheDocument();
  });

  it("clearly distinguishes verified resolution", () => {
    render(<ResolutionBadge status="resolved_verified" />);
    expect(screen.getByText("Verified resolved")).toBeInTheDocument();
  });
});

describe("empty state", () => {
  it("shows the title and description", () => {
    render(<EmptyState title="No investigations yet" description="Start one to see it here." />);
    expect(screen.getByText("No investigations yet")).toBeInTheDocument();
    expect(screen.getByText("Start one to see it here.")).toBeInTheDocument();
  });
});
