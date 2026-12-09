import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ResolutionBadge, SeverityBadge, StatusBadge } from "./domain";
import { EmptyState } from "./ui/primitives";

describe("domain badges", () => {
  it("renders a workflow status label", () => {
    render(<StatusBadge status="awaiting_approval" />);
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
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
