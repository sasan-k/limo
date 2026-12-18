import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";

import type { Run } from "@/api/types";
import { RunGitState } from "@/components/RunGitState";

const run = (git: Run["git"]): Run =>
  ({
    id: "r1",
    project: "shop",
    agent: "build",
    status: "succeeded",
    model: "m",
    created_at: "2026-12-17T20:00:00Z",
    git,
  }) as Run;

test("a build that left its fix uncommitted shows the files, no commits and nothing to push", () => {
  render(<RunGitState run={run({ uncommitted: 2, files: ["a.go", "b.go"], commits: 0, unpushed: 0 })} />);
  const git = screen.getByRole("region", { name: "git" });
  expect(git).toHaveTextContent("2 uncommitted files");
  expect(git).toHaveTextContent("0 commits made");
  expect(git).toHaveTextContent("0 not pushed");
  const files = within(git).getByRole("list", { name: "uncommitted files" });
  expect(
    within(files)
      .getAllByRole("listitem")
      .map((li) => li.textContent),
  ).toEqual(["a.go", "b.go"]);
});

test("a run with no git record (not a build, or an older run) shows nothing", () => {
  const { container } = render(<RunGitState run={run(null)} />);
  expect(container).toBeEmptyDOMElement();
});
