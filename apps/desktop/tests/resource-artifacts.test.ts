import { describe, expect, it } from "vitest";
import { normalizeReviewDeck } from "../src/services/resourceArtifacts";

describe("normalizeReviewDeck", () => {
  it("keeps legacy slides readable", () => {
    const slides = normalizeReviewDeck({
      slides: [{ type: "concept", title: "分区机制", body: "旧课件正文", bullets: ["基准归位"] }],
    });

    expect(slides).toHaveLength(1);
    expect(slides[0].title).toBe("分区机制");
    expect(slides[0].visual.kind).toBe("");
    expect(slides[0].visual.nodes).toEqual([]);
    expect(slides[0].speakerNote).toBe("");
  });

  it("upgrades legacy list slides into visual models", () => {
    const slides = normalizeReviewDeck({
      slides: [{ type: "process", title: "分区过程", steps: ["选基准", "移动指针", "递归子区间"] }],
    });

    expect(slides[0].visual.kind).toBe("flow");
    expect(slides[0].visual.nodes.map((node) => node.label)).toEqual(["选基准", "移动指针", "递归子区间"]);
  });

  it("normalizes controlled visual scenes", () => {
    const slides = normalizeReviewDeck({
      slides: [{
        type: "comparison",
        title: "局部与整体",
        visual: {
          kind: "comparison",
          title: "判断边界",
          nodes: [
            { label: "基准归位", detail: "位置已经确定", tone: "success" },
            { label: "整体有序", detail: "仍需递归", tone: "unsupported" },
          ],
        },
      }],
    });

    expect(slides[0].type).toBe("comparison");
    expect(slides[0].visual.kind).toBe("comparison");
    expect(slides[0].visual.nodes[0].tone).toBe("success");
    expect(slides[0].visual.nodes[1].tone).toBe("primary");
  });
});
