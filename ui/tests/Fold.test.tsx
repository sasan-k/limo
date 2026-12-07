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
