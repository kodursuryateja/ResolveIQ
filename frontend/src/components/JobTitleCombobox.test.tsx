import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", () => ({
  api: vi.fn().mockResolvedValue({
    groups: [
      {
        name: "Business and customer",
        titles: [
          {
            id: "business_user",
            title: "Business User",
            group: "Business and customer",
            requested_role: "customer",
            requested_role_label: "Customer / Requester",
            responsibilities: "Raise and track business service requests.",
            requires_verification: false,
          },
        ],
      },
      {
        name: "Technical",
        titles: [
          {
            id: "software_engineer",
            title: "Software Engineer",
            group: "Technical",
            requested_role: "responder",
            requested_role_label: "IT Responder",
            responsibilities: "Investigate application defects and propose remediation.",
            requires_verification: true,
          },
        ],
      },
    ],
    titles: [
      {
        id: "business_user",
        title: "Business User",
        group: "Business and customer",
        requested_role: "customer",
        requested_role_label: "Customer / Requester",
        responsibilities: "Raise and track business service requests.",
        requires_verification: false,
      },
      {
        id: "software_engineer",
        title: "Software Engineer",
        group: "Technical",
        requested_role: "responder",
        requested_role_label: "IT Responder",
        responsibilities: "Investigate application defects and propose remediation.",
        requires_verification: true,
      },
    ],
    minimum_role: "customer",
    notice: "A job title never grants a role by itself.",
  }),
}));

import { JobTitleCombobox } from "./JobTitleCombobox";

function Harness() {
  const [value, setValue] = useState<string | null>("business_user");
  return <JobTitleCombobox value={value} onChange={setValue} id="test-title" />;
}

describe("job title combobox", () => {
  it("searches grouped titles and previews the requested role", async () => {
    render(<Harness />);

    const trigger = screen.getByRole("combobox", { name: /Job title/i });
    await waitFor(() => expect(trigger).toBeEnabled());
    fireEvent.click(trigger);

    const search = screen.getByRole("searchbox", { name: "Search job titles" });
    fireEvent.change(search, { target: { value: "software" } });

    const option = screen.getByRole("option", { name: /Software Engineer/ });
    fireEvent.click(option);

    expect(screen.getByText(/Requests: IT Responder/i)).toBeInTheDocument();
    expect(screen.getByText(/administrator verification required/i)).toBeInTheDocument();
    expect(screen.getByText(/Investigate application defects/i)).toBeInTheDocument();
    expect(
      screen.getByRole("combobox", { name: /Software Engineer/i }),
    ).toBeInTheDocument();
  });
});
