import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { expectNoA11yViolations } from "@/test/a11y";
import { ConfirmDialog } from "../ui/confirm-dialog";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { Field, Input } from "../ui/form";
import { ScrollRegion } from "../ui/scroll-region";
import { TD, TH, THead, TR, Table } from "../ui/table";
import { ToastProvider, useToast } from "../ui/toast";

function Opener({ children }: { children: (open: boolean, set: (v: boolean) => void) => React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Open it
      </button>
      {children(open, setOpen)}
    </>
  );
}

describe("Dialog focus management", () => {
  it("moves focus to the first form control, not the close button, and restores it to the opener on Esc", async () => {
    const user = userEvent.setup();
    render(
      <Opener>
        {(open, set) => (
          <Dialog open={open} onOpenChange={set} title="New thing" description="Describe it" footer={<button type="button">Save</button>}>
            <Field label="Name">{(p) => <Input {...p} />}</Field>
          </Dialog>
        )}
      </Opener>,
    );
    const opener = screen.getByRole("button", { name: "Open it" });
    await user.click(opener);
    expect(screen.getByRole("dialog", { name: "New thing" })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveFocus();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(opener).toHaveFocus();
  });

  it("confirm dialogs start on Cancel so a destructive action is never the default", async () => {
    const user = userEvent.setup();
    render(
      <Opener>
        {(open, set) => <ConfirmDialog open={open} onOpenChange={set} title="Delete it" confirmLabel="Delete" variant="danger" onConfirm={() => undefined} />}
      </Opener>,
    );
    await user.click(screen.getByRole("button", { name: "Open it" }));
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  it("traps Tab inside the dialog", async () => {
    const user = userEvent.setup();
    render(
      <Opener>
        {(open, set) => (
          <Dialog open={open} onOpenChange={set} title="Trap" footer={<button type="button">Done</button>}>
            <Field label="Only field">{(p) => <Input {...p} />}</Field>
          </Dialog>
        )}
      </Opener>,
    );
    await user.click(screen.getByRole("button", { name: "Open it" }));
    const dialog = screen.getByRole("dialog");
    for (let i = 0; i < 6; i++) {
      await user.tab();
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
  });

  it("has no axe violations", async () => {
    const user = userEvent.setup();
    render(
      <Opener>
        {(open, set) => (
          <Dialog open={open} onOpenChange={set} title="Axe me" description="Some text" footer={<button type="button">Save</button>}>
            <Field label="Name" hint="A hint" required>
              {(p) => <Input {...p} />}
            </Field>
          </Dialog>
        )}
      </Opener>,
    );
    await user.click(screen.getByRole("button", { name: "Open it" }));
    await expectNoA11yViolations(screen.getByRole("dialog"));
  });
});

describe("keyboard-reachable scrolling", () => {
  it("wraps tables in a labelled, focusable region", async () => {
    render(
      <Table aria-label="Clients">
        <THead>
          <TR>
            <TH>Name</TH>
          </TR>
        </THead>
        <tbody>
          <TR>
            <TD>Acme</TD>
          </TR>
        </tbody>
      </Table>,
    );
    const region = screen.getByRole("region", { name: "Clients" });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(within(region).getByRole("table", { name: "Clients" })).toBeInTheDocument();
    await expectNoA11yViolations(region);
  });

  it("ScrollRegion can render a <pre> and is focusable with a name", async () => {
    render(
      <ScrollRegion as="pre" label="CLI output" className="overflow-auto">
        line one
      </ScrollRegion>,
    );
    const el = screen.getByRole("region", { name: "CLI output" });
    expect(el.tagName).toBe("PRE");
    el.focus();
    expect(el).toHaveFocus();
  });
});

describe("EmptyState heading", () => {
  it("is an h2 by default and can be an h3 under a section heading", () => {
    const { rerender } = render(<EmptyState title="Nothing here" />);
    expect(screen.getByRole("heading", { level: 2, name: "Nothing here" })).toBeInTheDocument();
    rerender(<EmptyState as="h3" title="Nothing here" />);
    expect(screen.getByRole("heading", { level: 3, name: "Nothing here" })).toBeInTheDocument();
  });
});

describe("Toast timing (WCAG 2.2.1)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  function Trigger() {
    const toast = useToast();
    return (
      <button type="button" onClick={() => toast.info("Saved", "It worked")}>
        Go
      </button>
    );
  }

  it("auto-dismisses, but not while the pointer is over it", () => {
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    act(() => screen.getByRole("button", { name: "Go" }).click());
    const toast = screen.getByRole("status");
    expect(toast).toHaveTextContent("Saved");

    fireEvent.mouseEnter(toast);
    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(screen.getByRole("status")).toBeInTheDocument();

    fireEvent.mouseLeave(toast);
    act(() => {
      vi.advanceTimersByTime(5_100);
    });
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("keeps the toast while its dismiss button has focus, then dismisses after blur", () => {
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    act(() => screen.getByRole("button", { name: "Go" }).click());
    const dismiss = screen.getByRole("button", { name: "Dismiss notification" });
    act(() => dismiss.focus());
    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(screen.getByRole("status")).toBeInTheDocument();

    act(() => dismiss.blur());
    act(() => {
      vi.advanceTimersByTime(5_100);
    });
    expect(screen.queryByRole("status")).toBeNull();
  });
});
