import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/vue";

const { api, push } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn() },
  push: vi.fn(),
}));

vi.mock("@/services/api", () => ({ api }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }));

import SchoolIntelligenceToast from "@/components/SchoolIntelligenceToast.vue";

describe("startup school intelligence refresh", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.get.mockResolvedValue({ data: { items: [{ program_id: 1 }] } });
    api.post.mockResolvedValue({
      data: { status: "completed", created: 2, updated: 1, schools: [{ program_id: 1 }] },
    });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  it("refreshes followed schools and reports the result without blocking the page", async () => {
    let completeSync: (value: { data: { status: string; created: number; updated: number; schools: Array<{ program_id: number }> } }) => void;
    api.post.mockImplementationOnce(() => new Promise((resolve) => {
      completeSync = resolve;
    }));
    render(SchoolIntelligenceToast);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/notifications/sync-school-intelligence",
      undefined,
      { timeout: 45_000 },
    ));
    completeSync!({
      data: { status: "completed", created: 2, updated: 1, schools: [{ program_id: 1 }] },
    });
    await waitFor(() => expect(screen.getByText("院校情报已更新")).toBeTruthy());
    expect(screen.getByText("新增 2 条，更新 1 条已筛选情报")).toBeTruthy();
  });
});
