import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";
import { describe, expect, it } from "vitest";
import App from "../App.jsx";

const nav = (name) => userEvent.click(screen.getByRole("button", { name: new RegExp(name, "i") }));
const ready = async () => { render(<App />); await screen.findByRole("heading", { name: "Overview" }); };

describe("IITM Infrastructure Intelligence UI against the live API", () => {
  it("overview shows real, engine-calculated metrics and flags unrecorded data", async () => {
    await ready();
    const machines = (await screen.findByText("Machines")).closest(".metric");
    expect(within(machines).getByText("24")).toBeInTheDocument();
    const power = screen.getByText("Total recorded machine power rating").closest(".metric");
    expect(within(power).getByText("25,700")).toBeInTheDocument();
    expect(screen.getByText("Total rack capacity").closest(".metric")).toHaveTextContent("84");
    expect(screen.getByText("PDU total sockets").closest(".metric")).toHaveTextContent("Not recorded");
    expect(await screen.findByText("RAC-01")).toBeInTheDocument();
    expect(screen.getAllByText(/no recorded U size/i).length).toBeGreaterThan(0);
  });

  it("loads the cross-RAC example, runs it and exposes the calculation scope", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Advanced query");
    const sel = await screen.findByLabelText("Load an example");
    await waitFor(() => expect(within(sel).getAllByRole("option").length).toBeGreaterThan(10));
    await user.selectOptions(sel, "people_in_rac_totals");
    expect(screen.getByLabelText("Query specification").textContent).toContain('"exists"');
    await waitFor(() => expect(screen.getByText(/query is valid/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Run query" }));
    const table = await screen.findByRole("table", {}, { timeout: 10000 });
    expect(within(table).getByText("Prof. Athi Narayanan")).toBeInTheDocument();
    expect(screen.getByText(/7 of 10 people selected/)).toBeInTheDocument();
    // calculation cards with included / excluded accounting
    expect(screen.getAllByText(/Sum of Recorded power rating/)[0]).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: /Show calculation/ })[0]);
    expect(await screen.findAllByText(/independent of any selection filter/)).not.toHaveLength(0);
  });

  it("builds a query from scratch with relationship step, calculation and grouping", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Advanced query");
    await user.selectOptions(await screen.findByLabelText("Starting entity"), "RAC");
    await user.selectOptions(screen.getByLabelText("Add relationship"), "reverse|INSTALLED_IN|MACHINE");
    await user.click(screen.getByRole("button", { name: "Add calculation" }));
    await user.selectOptions(screen.getByLabelText("Calculation"), "sum");
    const aliasSel = screen.getAllByLabelText("Records from").find((s) => s.value === "machine") || screen.getAllByLabelText("Records from").pop();
    await user.selectOptions(aliasSel, "machine");
    await user.selectOptions(screen.getByLabelText("Field"), "power_watts");
    await user.click(screen.getByRole("button", { name: "Add grouping" }));
    const spec = () => JSON.parse(screen.getByLabelText("Query specification").textContent);
    await waitFor(() => expect(spec().measures[0]).toMatchObject({ fn: "sum", alias: "machine", field: "power_watts" }));
    expect(spec().expand[0]).toMatchObject({ relation: "INSTALLED_IN", direction: "reverse", to: "MACHINE" });
    expect(spec().group_by).toEqual([{ alias: "subject" }]);
    await waitFor(() => expect(screen.getByText(/query is valid/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Run query" }));
    const table = await screen.findByRole("table", {}, { timeout: 10000 });
    expect(within(table).getByText("RAC-01")).toBeInTheDocument();
    expect(within(table).getByText("13,700")).toBeInTheDocument();
    expect(within(table).getByText("12,000")).toBeInTheDocument();
  });

  it("adds nested filters and reports validation errors from the server", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Advanced query");
    await user.selectOptions(await screen.findByLabelText("Starting entity"), "MACHINE");
    await user.click(screen.getAllByRole("button", { name: "Add filter" })[0]);
    await user.selectOptions(screen.getByLabelText("Field"), "memory_in_gb");
    await user.selectOptions(screen.getByLabelText("Operator"), "gt");
    const num = within(screen.getByText("2. Select starting records where").closest(".card")).getByRole("spinbutton");
    await user.type(num, "128");
    const spec = () => JSON.parse(screen.getByLabelText("Query specification").textContent);
    await waitFor(() => expect(spec().where.conditions[0]).toMatchObject({ field: "memory_in_gb", op: "gt", value: 128 }));
    await waitFor(() => expect(screen.getByText(/query is valid/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Run query" }));
    const table = await screen.findByRole("table", {}, { timeout: 10000 });
    expect(within(table).getByText("M305")).toBeInTheDocument();      // 512 GB
    expect(within(table).queryByText("M325")).not.toBeInTheDocument(); // 100 GB is filtered out
    // nest a group: AND of (RAM > 128) and a new blank group (id equals "") matches nothing -> explicit empty state
    await user.click(screen.getByRole("button", { name: "Add group" }));
    await waitFor(() => expect(spec().where.conditions[1].op).toBe("and"));
    await user.click(screen.getByRole("button", { name: "Run query" }));
    expect(await screen.findByText(/No records match this query/, {}, { timeout: 10000 })).toBeInTheDocument();
    // an invalid spec is reported by the server-side validator
    await user.click(screen.getByRole("button", { name: "Edit JSON" }));
    const ta = screen.getByLabelText("Edit query JSON");
    await user.clear(ta);
    await user.click(ta);
    await user.paste('{"from":{"entity":"MACHINE"},"where":{"field":"nope","op":"eq","value":1}}');
    await user.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/Field 'nope' does not exist on MACHINE/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run query" })).toBeDisabled();
  });

  it("asks which record is meant when a name is ambiguous, then continues", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Advanced query");
    await user.click(await screen.findByRole("button", { name: "Edit JSON" }));
    const ta = screen.getByLabelText("Edit query JSON");
    await user.clear(ta); await user.click(ta);
    await user.paste('{"from":{"entity":"PERSON","refs":["Prof.Manivannan"]}}');
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Run query" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Run query" }));
    expect(await screen.findByText("Choose which record you mean")).toBeInTheDocument();
    const picks = screen.getAllByRole("button", { name: "Use this one" });
    expect(picks).toHaveLength(2);
    await user.click(picks[0]);
    await screen.findByRole("table", {}, { timeout: 10000 });
    expect(JSON.parse(screen.getByLabelText("Query specification").textContent).from.ids).toEqual(["PERSON0004"]);
  });

  it("explorer finds a machine, shows its details and complete electrical paths", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Relationship explorer");
    await user.type(await screen.findByLabelText("Search records"), "M325");
    await user.click(await screen.findByRole("button", { name: /M325/ }));
    expect(await screen.findByRole("heading", { name: "M325" })).toBeInTheDocument();
    expect(screen.getByText("Recorded power rating")).toBeInTheDocument();
    expect(await screen.findByText(/installed in rac/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Connectivity paths" }));
    expect(await screen.findAllByText("DB1-ZG")).not.toHaveLength(0);
    expect(screen.getAllByText("UPS3-ZG").length).toBeGreaterThan(0);
  });

  it("explorer expands and collapses relationship branches", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Relationship explorer");
    await user.type(await screen.findByLabelText("Search records"), "PDU1-ZG");
    await user.click(await screen.findByRole("button", { name: /PDU1-ZG/ }));
    const toggles = await screen.findAllByRole("button", { name: "Expand" });
    await user.click(toggles[toggles.length - 1]);
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Collapse" }).length).toBeGreaterThan(0));
    await user.click(screen.getAllByRole("button", { name: "Collapse" })[0]);
  });

  it("analytics and data-quality pages render engine output", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Analytics");
    expect(await screen.findByText("RAC comparison")).toBeInTheDocument();
    expect(screen.getAllByRole("img", { name: "Bar chart" }).length).toBeGreaterThanOrEqual(8);
    await nav("Data quality");
    expect(await screen.findByText(/Socket is assigned to 2 PDUs/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Field coverage" }));
    expect(await screen.findByText("PDU total sockets")).toBeInTheDocument();
  });

  it("saves a query, lists it, and reruns it from the saved list", async () => {
    await ready();
    const user = userEvent.setup();
    await nav("Advanced query");
    await user.selectOptions(await screen.findByLabelText("Load an example"), "rack_capacity").catch(() => {});
    const sel = screen.getByLabelText("Load an example");
    await waitFor(() => expect(within(sel).getAllByRole("option").length).toBeGreaterThan(10));
    await user.selectOptions(sel, "rack_capacity");
    const name = `UI test ${Date.now()}`;
    const nameInput = screen.getByLabelText("Query name");
    await user.clear(nameInput); await user.type(nameInput, name);
    await user.click(screen.getByRole("button", { name: "Save as new" }));
    expect(await screen.findByText("Saved to Saved queries.")).toBeInTheDocument();
    await nav("Saved and history");
    const row = (await screen.findByText(name)).closest("tr");
    await user.click(within(row).getByRole("button", { name: "Run" }));
    await screen.findByRole("heading", { name: "Query builder" });
    expect(await screen.findByRole("table", {}, { timeout: 10000 })).toBeInTheDocument();
    await nav("Saved and history");
    await user.click(await screen.findByRole("tab", { name: "History" }));
    expect((await screen.findAllByText(/rack_capacity|Rack capacity report/i)).length).toBeGreaterThan(0);
    await user.click(await screen.findByRole("tab", { name: "Saved queries" }));
    const row2 = (await screen.findByText(name)).closest("tr");
    await user.click(within(row2).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByText(name)).not.toBeInTheDocument());
  });

  it("contact details are never hidden and there is no access-token setting", async () => {
    await ready();
    expect(screen.queryByText("Hidden")).not.toBeInTheDocument();
    await nav("Settings");
    expect(screen.queryByLabelText("Access token")).not.toBeInTheDocument();
    expect(await screen.findByLabelText("Edit token")).toHaveAttribute("type", "password");
  });
});
