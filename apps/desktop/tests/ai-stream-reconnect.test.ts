import { afterEach, describe, expect, it, vi } from "vitest";
import { setBackendConnection } from "@/services/api";
import { streamAiChat } from "@/services/aiStream";

const completion = {
  provider: "deepseek",
  model: "deepseek-v4-flash",
  confidence: 0.8,
  generated_at: "2026-08-04T00:00:00Z",
  run_id: 1,
  response_mode: "text",
  session_id: 1,
};

describe("AI stream backend reconnection", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(window, "yantu");
  });

  it("refreshes the backend connection and retries once after a provider switch", async () => {
    setBackendConnection({ baseUrl: "http://127.0.0.1:41001/api/v1", token: "old", status: "ready" });
    Object.defineProperty(window, "yantu", {
      configurable: true,
      value: {
        getBackendInfo: vi.fn().mockResolvedValue({
          baseUrl: "http://127.0.0.1:41002/api/v1",
          token: "new",
          status: "ready",
        }),
        restartBackend: vi.fn(),
      },
    });

    const body = [
      'event: token\ndata: {"token":"已恢复"}',
      `event: complete\ndata: ${JSON.stringify(completion)}`,
      "",
    ].join("\n\n");
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
    vi.stubGlobal("fetch", fetchMock);

    let content = "";
    await streamAiChat({
      message: "分析截图",
      responseMode: "text",
      onToken: (token) => { content += token; },
    });

    expect(content).toBe("已恢复");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1][0])).toContain("41002");
    expect(window.yantu?.getBackendInfo).toHaveBeenCalledOnce();
  });

  it("returns a readable error if reconnection also fails", async () => {
    setBackendConnection({ baseUrl: "http://127.0.0.1:41001/api/v1", token: "old", status: "ready" });
    Object.defineProperty(window, "yantu", {
      configurable: true,
      value: {
        getBackendInfo: vi.fn().mockRejectedValue(new Error("backend unavailable")),
        restartBackend: vi.fn(),
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    await expect(streamAiChat({
      message: "分析截图",
      responseMode: "text",
      onToken: vi.fn(),
    })).rejects.toThrow("本地智能服务连接中断");
  });
});
