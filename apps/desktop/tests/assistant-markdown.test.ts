import { describe, expect, it } from "vitest";
import { hasRenderableAssistantContent, renderAssistantMarkdown } from "@/utils/assistantMarkdown";

describe("assistant markdown rendering", () => {
  it("renders display and inline LaTeX through KaTeX", () => {
    const html = renderAssistantMarkdown(String.raw`公式为 \[1 + 2 + 4 + \dots + 2^{h-1} = 2^h - 1\]，因此行内是 \(2^h - 1\)。`);

    expect(html).toContain("assistant-math-display");
    expect(html.match(/class=\"katex/g)?.length).toBeGreaterThanOrEqual(2);
    expect(html).toContain("⋯");
    expect(html).not.toContain("<p>公式为 <div");
  });

  it("supports dollar-delimited formulas and Chinese mixed explanations", () => {
    const html = renderAssistantMarkdown(String.raw`满二叉树节点数满足 $N = 2^h - 1$。

$$\sum_{i=0}^{h-1}2^i = 2^h - 1$$`);

    expect(html.match(/class=\"katex/g)?.length).toBeGreaterThanOrEqual(2);
    expect(html).toContain("满二叉树节点数满足");
    expect(html).toContain("assistant-math-display");
  });

  it("keeps Markdown structure while protecting code from math conversion", () => {
    const html = renderAssistantMarkdown("## 结论\n\n- 第一项\n- 第二项\n\n`$not_math$`");

    expect(html).toContain("<h2>");
    expect(html).toContain("<ul>");
    expect(html).toContain("$not_math$");
    expect(html).not.toContain("assistant-math");
  });

  it("falls back safely for invalid LaTeX", () => {
    const html = renderAssistantMarkdown(String.raw`\[\notacommand{\]`);

    expect(html).toContain("assistant-math-invalid");
    expect(html).toContain(String.raw`\notacommand`);
  });

  it("does not render empty completed assistant messages", () => {
    expect(hasRenderableAssistantContent("")).toBe(false);
    expect(hasRenderableAssistantContent("", true)).toBe(true);
    expect(hasRenderableAssistantContent("", false, "连接失败")).toBe(true);
    expect(hasRenderableAssistantContent("有内容")).toBe(true);
  });
});
