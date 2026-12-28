import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useAssistantStore } from "@/stores/assistant";

const { runAssistantStream } = vi.hoisted(() => ({
  runAssistantStream: vi.fn(),
}));

vi.mock("@/services/domains/assistantService", () => ({
  loadAssistantConversation: vi.fn(),
  runAssistantStream,
}));

describe("assistant screenshot context flow", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    runAssistantStream.mockReset();
  });

  it("sends the understood screenshot context and reveals citations only after completion", async () => {
    let observedCitationsDuringStream = -1;
    const store = useAssistantStore();
    runAssistantStream.mockImplementation(async (options) => {
      expect(options.message).toContain("[屏幕截图理解]");
      expect(options.displayMessage).toBe("请解答");
      expect(options.attachmentPreview).toBe("data:image/jpeg;base64,dGVzdA==");
      expect(options.message).toContain("题目要求分析快速排序边界");
      options.onCitation({
        document_name: "数据结构讲义",
        page_number: 12,
        heading_path: [],
        excerpt: "快速排序",
        source_id: 7,
        source_type: "local",
      });
      observedCitationsDuringStream = store.messages.at(-1)?.citations?.length ?? -1;
      options.onToken("解析");
      options.onComplete({
        provider: "spark",
        model: "spark-x",
        confidence: 0.9,
        generated_at: "2026-07-31T00:00:00Z",
        run_id: 1,
        response_mode: "text",
        session_id: 2,
      });
    });

    const result = await store.sendMessage({
      message: "请解答",
      displayMessage: "请解答",
      imagePreview: "data:image/jpeg;base64,dGVzdA==",
      responseMode: "text",
      prepareMessage: async () => "请解答\n\n[屏幕截图理解]\n题目要求分析快速排序边界",
      preparingText: "正在理解截图并整理问题上下文…",
    });

    expect(result).toBe(true);
    expect(store.messages.at(-2)?.content).toBe("请解答");
    expect(store.messages.at(-2)?.imagePreview).toBe("data:image/jpeg;base64,dGVzdA==");
    expect(observedCitationsDuringStream).toBe(0);
    expect(store.messages.at(-1)?.citations).toHaveLength(1);
    expect(store.messages.at(-1)?.content).toBe("解析");
    expect(store.messages.at(-1)?.status).toBe("completed");
  });

  it("keeps streamed content and offers retry when a response ends early", async () => {
    const store = useAssistantStore();
    runAssistantStream.mockImplementationOnce(async (options) => {
      options.onToken("已经生成的一半内容");
      throw new Error("Agent 响应连接提前结束，请重试。");
    });

    const result = await store.sendMessage({
      message: "继续回答",
      responseMode: "text",
    });

    const answer = store.messages.at(-1);
    expect(result).toBe(false);
    expect(answer?.content).toBe("已经生成的一半内容");
    expect(answer?.status).toBe("failed");
    expect(answer?.retryable).toBe(true);
    expect(answer?.error).toContain("连接提前结束");
  });
});
