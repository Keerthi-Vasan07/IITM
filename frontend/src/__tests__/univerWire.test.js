import { describe, expect, it } from "vitest";
import { sheetToWire, styleFromUniver, styleToUniver, wireToSheet } from "../components/univerWire.js";

const wire = {
  name: "RAC-X", rows: 3, cols: 3,
  cells: [[0, 0, "S.NO", null, 0, "s"], [1, 0, 5, null, -1, "n"], [1, 1, 10, "=A2*2", -1, "n"]],
  styles: [{ b: 1, bg: "#FFC000", ha: "center", bd: { t: ["thin", "#000000"] }, nf: "0.00" }],
  merges: [[0, 1, 0, 2]], colWidths: { 0: 120 }, rowHeights: { 0: 30 }, frozen: null,
};

describe("worksheet <-> Univer conversion", () => {
  it("round-trips styles", () => {
    const s = wire.styles[0];
    expect(styleFromUniver(styleToUniver(s))).toEqual(s);
  });
  it("keeps values, formulas, merges and sizes when nothing changed", () => {
    const { sheet, styles } = wireToSheet(wire, "RAC-X");
    expect(sheet.cellData[1][1].f).toBe("=A2*2");
    const back = sheetToWire("RAC-X", sheet, styles, { origRows: wire.rowHeights, origCols: wire.colWidths });
    expect(back.cells.map((c) => c.slice(0, 4))).toEqual(wire.cells.map((c) => c.slice(0, 4)));
    expect(back.merges).toEqual(wire.merges);
    expect(back.colWidths).toEqual({ 0: 120 });
    expect(back.rowHeights).toEqual({ 0: 30 });
    expect(back.structural).toEqual([]);
  });
  it("sends an edited cell and drops a cleared one", () => {
    const { sheet, styles } = wireToSheet(wire, "RAC-X");
    sheet.cellData[1][0].v = "7"; sheet.cellData[1][0].t = 2;
    delete sheet.cellData[0][0];
    const back = sheetToWire("RAC-X", sheet, styles);
    expect(back.cells.find((c) => c[0] === 1 && c[1] === 0)[2]).toBe(7);
    expect(back.cells.find((c) => c[0] === 0 && c[1] === 0)).toBeUndefined();
  });
  it("does not send sizes the user did not touch", () => {
    const { sheet, styles } = wireToSheet(wire, "RAC-X");
    const back = sheetToWire("RAC-X", sheet, styles);
    expect(back.colWidths).toEqual({});
  });
});
