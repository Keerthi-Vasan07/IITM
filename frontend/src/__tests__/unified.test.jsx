import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";
import { describe, expect, it } from "vitest";
import App from "../App.jsx";
import MachineEditor from "../components/MachineEditor.jsx";

const nav = (name) => userEvent.click(screen.getByRole("button", { name: new RegExp(name, "i") }));
const ready = async () => { render(<App />); await screen.findByRole("heading", { name: "Overview" }); };

describe("unified platform UI against the live API", () => {
  it("navigation contains the 3D twin, guided questions, inventory and data management alongside the existing pages", async () => {
    await ready();
    for (const label of ["3D Digital Twin", "Ask a question", "Inventory", "Relationship explorer", "Analytics", "Data quality", "Advanced query", "Saved and history", "Excel / data management", "Settings"])
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
  });

  it("ready-made question: which person owns the most machines", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Ask a question");
    await user.click(await screen.findByRole("button", { name: "Which person owns the most machines?" }));
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(screen.getAllByText(/Prof\./).length).toBeGreaterThan(0), { timeout: 15000 });
    expect(screen.getByRole("button", { name: "Refine in Advanced query" })).toBeInTheDocument();
  });

  it("guided builder: entity → operation → choose record → run, with duplicate names kept apart", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Ask a question");
    await user.click(await screen.findByRole("tab", { name: "Guided builder" }));
    await user.click(screen.getByRole("button", { name: "Person" }));
    await user.click(await screen.findByRole("button", { name: /View associated machines/ }));
    const sel = await screen.findByLabelText("Person");
    await waitFor(() => expect(within(sel).getAllByRole("option").length).toBe(11));
    const mani = within(sel).getAllByRole("option").filter((o) => /Manivannan/.test(o.textContent));
    expect(mani).toHaveLength(2);
    expect(mani[0].textContent).not.toBe(mani[1].textContent);
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    await user.selectOptions(sel, within(sel).getAllByRole("option").find((o) => /Athi/.test(o.textContent)));
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(screen.getAllByText("M325").length).toBeGreaterThan(0), { timeout: 15000 });
  });

  it("inventory lists all 24 machines with View in 3D actions and filters", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Inventory");
    await waitFor(() => expect(document.querySelectorAll("table.t tbody tr").length).toBe(24), { timeout: 15000 });
    expect(screen.getAllByRole("button", { name: "View in 3D" }).length).toBe(24);
    await user.type(screen.getByLabelText("Filter table"), "M325");
    await waitFor(() => expect(document.querySelectorAll("table.t tbody tr").length).toBe(1));
  });

  it("machine editor: sections, visible contacts, validation message, Save persists, Cancel discards", async () => {
    const user = userEvent.setup();
    render(<MachineEditor machineId="MACHINE0003" />);
    await screen.findByText("A · Person details");
    expect(screen.getByText("B · Machine details")).toBeInTheDocument();
    expect(screen.getByText("C · Power details")).toBeInTheDocument();
    expect(screen.queryByText("[restricted]")).not.toBeInTheDocument();
    expect(screen.getByText(/not measured electricity consumption/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const ip = screen.getByLabelText("IP address");
    await user.clear(ip); await user.type(ip, "nonsense");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/valid IPv4\/IPv6/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("IP address")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const host = screen.getByLabelText("Hostname");
    await user.clear(host); await user.type(host, "ui-test-host");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Saved to the workbook/, {}, { timeout: 15000 })).toBeInTheDocument();
    expect(screen.getByText("ui-test-host")).toBeInTheDocument();
  });

  it("data management shows workbook, validation status and backups", async () => {
    await ready();
    await nav("Excel / data management");
    expect(screen.getByRole("tab", { name: "Workbook editor" })).toBeInTheDocument();   // the browser spreadsheet is the default tab
    await userEvent.click(screen.getByRole("tab", { name: "Workbook, backups and archives" }));
    expect((await screen.findAllByText(/dataset_v1.xlsx/)).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Regenerate data from workbook" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "Download workbook" })).toHaveAttribute("href", "/api/data/workbook");
  });
});
