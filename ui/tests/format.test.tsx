import { expect, test } from "vitest";

import { formatShortTime, formatTime } from "@/lib/format";

test("times show in US Eastern, standard and daylight", () => {
  expect(formatTime("2026-11-26T14:05:00+00:00")).toBe("2026-11-26 09:05 EST");
  expect(formatTime("2026-07-04T14:05:00Z")).toBe("2026-07-04 10:05 EDT");
  expect(formatShortTime("2026-11-27T03:30:00+00:00")).toBe("11-26 22:30");
  expect(formatTime(null)).toBe("—");
});
