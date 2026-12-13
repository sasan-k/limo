import { expect, test } from "vitest";

import { formatAgo, formatShortTime, formatTime } from "@/lib/format";

test("times show in US Eastern, standard and daylight", () => {
  expect(formatTime("2026-11-26T14:05:00+00:00")).toBe("2026-11-26 09:05 EST");
  expect(formatTime("2026-07-04T14:05:00Z")).toBe("2026-07-04 10:05 EDT");
  expect(formatShortTime("2026-11-27T03:30:00+00:00")).toBe("11-26 22:30");
  expect(formatTime(null)).toBe("—");
});

test("how long ago, in one unit", () => {
  const now = Date.parse("2026-12-13T12:00:00Z");
  expect(formatAgo("2026-12-13T11:59:15Z", now)).toBe("45 seconds ago");
  expect(formatAgo("2026-12-13T11:59:00Z", now)).toBe("1 minute ago");
  expect(formatAgo("2026-12-13T11:48:00Z", now)).toBe("12 minutes ago");
  expect(formatAgo("2026-12-13T09:00:00Z", now)).toBe("3 hours ago");
  expect(formatAgo("2026-12-11T12:00:00Z", now)).toBe("2 days ago");
  expect(formatAgo(null, now)).toBe("—");
});
