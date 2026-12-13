import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, vi } from "vitest";

import type { AgentCard } from "@/api/types";
import { App } from "@/App";

/** Stand-in for the browser EventSource; `emit` delivers one SSE event to listeners. */
export class FakeEventSource {
  static last: FakeEventSource | null = null;
  readonly url: string;
  private listeners = new Map<string, Array<() => void>>();

  constructor(url: string) {
    this.url = url;
    FakeEventSource.last = this;
  }

  addEventListener(type: string, listener: () => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {}

  emit(type: string): void {
    for (const listener of this.listeners.get(type) ?? []) listener();
  }
}

/** Engine stub: GET /api/agent-cards answers with whatever `cards.current` holds at call time. */
export function serveCards(cards: { current: AgentCard[] }, status = 200): void {
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path.startsWith("/api/agent-runs")
        ? new Response("[]", { status: 200 })
        : new Response(JSON.stringify(cards.current), { status }),
    ),
  );
}

export type ApiCall = { method: string; path: string; body: unknown };

/** A GET answer served as plain text, not JSON (a report endpoint). */
export class PlainText {
  constructor(readonly text: string) {}
}

/** Engine stub for any GET path in `routes.current` (else 404); records every call in the returned list.
 * A route value `{ status, body }` under key `"POST <path>"` answers that POST. */
export function serveApi(routes: { current: Record<string, unknown> }): ApiCall[] {
  const calls: ApiCall[] = [];
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const bare = method === "GET" ? path : `${method} ${path}`;
      // the light ticket detail (?docs=false) falls back to the plain detail path when a test serves only that
      const key = bare in routes.current ? bare : bare.replace(/\?docs=false$/, "");
      if (!(key in routes.current)) return new Response("{}", { status: 404 });
      const value = routes.current[key];
      if (method === "GET") {
        const body = value instanceof PlainText ? value.text : JSON.stringify(value);
        return new Response(body, { status: 200 });
      }
      const reply = value as { status: number; body: unknown };
      return new Response(JSON.stringify(reply.body), { status: reply.status });
    }),
  );
  return calls;
}

/** Renders the whole app with a fresh query client (no retries), then opens `page` (Home by default). */
export function renderApp(page?: string): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
  if (page) fireEvent.click(screen.getByRole("button", { name: page }));
}

export function card(overrides: Partial<AgentCard> = {}): AgentCard {
  return {
    agent: "build",
    model: "claude-haiku-5-5",
    state: "idle",
    project: "shop",
    requirement: null,
    ticket: "TKT-1",
    cost: "0.400000",
    last_run: {
      id: "r1",
      status: "succeeded",
      tokens: 52000,
      started_at: "2026-11-26T14:01:00+00:00",
      finished_at: "2026-11-26T14:05:00+00:00",
      duration_s: 240,
      tries: 1,
    },
    ...overrides,
  };
}

/** Opens the ticket details folds with these titles (their content may load on first open). */
/** Open a step of the ticket details' flow (Ticketed, Plan 1, Build 2, Review 1, MR #n …). */
export async function openStep(panel: ReturnType<typeof within>, name: RegExp): Promise<void> {
  const flow = within(await panel.findByRole("list", { name: "steps in order" }));
  fireEvent.click(flow.getByRole("button", { name }));
}

/** Open a step, then its fold titled `fold`, and wait until that fold (region `label`) shows `text`. */
export async function foldShows(
  panel: ReturnType<typeof within>,
  where: { step: RegExp; fold: string; label: string },
  text: string,
): Promise<void> {
  await openStep(panel, where.step);
  fireEvent.click(await panel.findByRole("heading", { name: where.fold }));
  await waitFor(() => expect(panel.getByRole("region", { name: where.label })).toHaveTextContent(text));
}

type Scope = Pick<typeof screen, "findByRole" | "getByRole">;

/** Open the ticket details' ⋯ menu and return the action named `name`. */
export async function menuItem(scope: Scope, name: RegExp): Promise<HTMLElement> {
  fireEvent.click(await scope.findByRole("button", { name: "Ticket actions" }));
  return scope.getByRole("menuitem", { name });
}

/** Open the ⋯ menu and choose an action. */
export async function pickAction(scope: Scope, name: RegExp): Promise<void> {
  fireEvent.click(await menuItem(scope, name));
}
