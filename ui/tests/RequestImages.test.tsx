import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Requirement, RequirementDetail } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/requirements";

const saved: Requirement = {
  id: "RQ-5",
  title: "Fix the cart",
  status: "new",
  error: null,
  created_at: "2026-12-22T10:00:00+00:00",
};

function detail(overrides: Partial<RequirementDetail> = {}): RequirementDetail {
  return {
    ...saved,
    body: "Fix the cart.\n",
    files: [],
    runs: [],
    revisable: false,
    cancel_blocker: "",
    archive_blocker: "",
    tickets: [],
    images: [],
    ...overrides,
  };
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("a pasted screenshot is linked in the text, previewed and saved with the requirement", async () => {
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [] as Requirement[],
      [`POST ${BASE}`]: { status: 201, body: saved },
      [`${BASE}/RQ-5`]: detail({ body: "Fix the cart.\n![s](images/s.png)\n", images: ["s.png"] }),
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Plan" }));
  const box = await screen.findByLabelText("New requirements");
  fireEvent.change(box, { target: { value: "Fix the cart." } });
  const file = new File([new Uint8Array([137, 80, 78, 71])], "image.png", { type: "image/png" });
  fireEvent.paste(box, { clipboardData: { files: [file] } });
  const pictures = within(await screen.findByRole("list", { name: "pictures" }));
  const img = pictures.getByRole("img");
  expect(img.getAttribute("src")).toMatch(/^data:image\/png;base64,/);
  const name = img.getAttribute("alt") ?? "";
  expect((box as HTMLTextAreaElement).value).toBe(`Fix the cart.\n![${name}](images/${name})\n`);

  routes.current[BASE] = [saved];
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const post = calls.find((c) => c.method === "POST");
  expect(post?.body).toEqual({
    body: `Fix the cart.\n![${name}](images/${name})\n`,
    images: [{ name, data: "iVBORw==" }],
  });
  const view = within(await screen.findByRole("article", { name: "requirement RQ-5" }));
  const shown = within(view.getByRole("list", { name: "request pictures" })).getByRole("img");
  expect(shown).toHaveAttribute("src", `${BASE}/RQ-5/images/s.png`);
});

test("removing a pasted picture drops its link from the text", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], [BASE]: [] } });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Plan" }));
  const box = await screen.findByLabelText("New requirements");
  const file = new File([new Uint8Array([1])], "a.png", { type: "image/png" });
  fireEvent.paste(box, { clipboardData: { files: [file] } });
  const remove = await screen.findByRole("button", { name: /^Remove / });
  fireEvent.click(remove);
  expect((box as HTMLTextAreaElement).value).toBe("");
  expect(screen.queryByRole("list", { name: "pictures" })).not.toBeInTheDocument();
});
