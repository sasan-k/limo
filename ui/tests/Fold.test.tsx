import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";

import { Fold } from "@/components/Fold";

test("A ticket details section folds: closed unless open, its heading toggles it", () => {
  render(
    <>
      <Fold label="plan" title="Plan">
        <p>1. add total()</p>
      </Fold>
      <Fold label="summary" title="Summary" open>
        <p>bullets</p>
      </Fold>
    </>,
  );
  const plan = screen.getByRole("region", { name: "plan" });
  const details = plan.querySelector("details");
  expect(details?.open).toBe(false);
  expect(within(plan).getByText("1. add total()")).toBeInTheDocument(); // still in the page while folded
  fireEvent.click(within(plan).getByRole("heading", { name: "Plan" }));
  expect(details?.open).toBe(true);
  expect(screen.getByRole("region", { name: "summary" }).querySelector("details")?.open).toBe(true);
});

test("A lazy fold mounts its content on first open only, and keeps it after", async () => {
  render(
    <Fold label="plan" title="Plan" lazy>
      <p>1. add total()</p>
    </Fold>,
  );
  const plan = screen.getByRole("region", { name: "plan" });
  expect(within(plan).queryByText("1. add total()")).toBeNull();
  fireEvent.click(within(plan).getByRole("heading", { name: "Plan" }));
  expect(await within(plan).findByText("1. add total()")).toBeInTheDocument();
  fireEvent.click(within(plan).getByRole("heading", { name: "Plan" }));
  expect(within(plan).getByText("1. add total()")).toBeInTheDocument();
});
