import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RequestIdChip } from "../RequestIdChip";
import { Field, Input, Select, Textarea } from "../ui/form";
import { ScrollRegion } from "../ui/scroll-region";
import { TD, TH, THead, TR, Table } from "../ui/table";

/**
 * jsdom does not run layout or Tailwind, so these tests pin the utility classes that the phone-width fixes depend on
 * (found in the mobile layout pass, 375px). They fail if someone removes the class that prevents the defect; the
 * rendered result was verified in the browser pane at 375x812.
 */
describe("mobile layout contracts", () => {
  it("keeps sr-only text inside a scroll region (it is absolutely positioned and would widen the page otherwise)", () => {
    render(
      <ScrollRegion label="Packages" className="overflow-x-auto">
        <span className="sr-only">hidden helper</span>
      </ScrollRegion>,
    );
    const region = screen.getByRole("region", { name: "Packages" });
    expect(region.className.split(" ")).toContain("relative");
    expect(region.className.split(" ")).toContain("overflow-x-auto");
  });

  it("keeps the containing block even when no class name is passed", () => {
    render(<ScrollRegion label="Plain">x</ScrollRegion>);
    expect(screen.getByRole("region", { name: "Plain" }).className).toBe("relative");
  });

  it("renders form controls at 16px on phones so iOS does not zoom the page on focus", () => {
    render(
      <>
        <Field label="Name">{(p) => <Input {...p} />}</Field>
        <Field label="Kind">
          {(p) => (
            <Select {...p}>
              <option>a</option>
            </Select>
          )}
        </Field>
        <Field label="Notes">{(p) => <Textarea {...p} />}</Field>
      </>,
    );
    for (const el of [screen.getByLabelText("Name"), screen.getByLabelText("Kind"), screen.getByLabelText("Notes")]) {
      const classes = el.className.split(" ");
      expect(classes).toContain("text-base");
      expect(classes).toContain("sm:text-sm");
      expect(classes).not.toContain("text-sm");
    }
  });

  it("lets a long request id wrap instead of pushing the chip off screen", () => {
    render(<RequestIdChip requestId={"ecb18fca7cb54da7ae81ad9d33dda05c".repeat(2)} />);
    const code = screen.getByText(/ecb18fca/);
    expect(code.className).toContain("break-all");
    expect(code.className).toContain("min-w-0");
    expect(code.parentElement?.className).toContain("max-w-full");
  });

  it("gives links in table cells a tap target of at least 24px and lets secondary columns drop out on phones", () => {
    render(
      <Table aria-label="Things">
        <THead>
          <tr>
            <TH>Name</TH>
            <TH className="max-sm:hidden">Notes</TH>
          </tr>
        </THead>
        <tbody>
          <TR>
            <TD>
              <a href="/x">First</a>
            </TD>
            <TD className="max-sm:hidden">note</TD>
          </TR>
        </tbody>
      </Table>,
    );
    const cell = screen.getByRole("link", { name: "First" }).closest("td");
    expect(cell?.className).toContain("[&_a]:inline-block");
    expect(cell?.className).toContain("[&_a]:py-1");
    expect(screen.getByRole("columnheader", { name: "Notes" }).className).toContain("max-sm:hidden");
  });
});
