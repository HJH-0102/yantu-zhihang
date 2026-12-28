import { describe, expect, it } from "vitest";
import { selectLectureSources, type CourseWorkspaceSource } from "../src/services/domains/courseWorkspaceSources";

const sources: CourseWorkspaceSource[] = [
  { title: "408 检索索引", document_id: 1, heading_path: ["附录"], excerpt: "复习索引" },
  { title: "数据结构教材", document_id: 2, heading_path: ["第 1 章 数据结构的基本概念"], excerpt: "数据结构研究数据元素之间的逻辑关系。" },
  { title: "数据结构教材", document_id: 3, heading_path: ["第 2 章 线性表", "数组"], excerpt: "数组是线性表的顺序存储结构。" },
];

describe("selectLectureSources", () => {
  it("prioritizes direct evidence for the selected lesson", () => {
    const result = selectLectureSources(sources, "1.1 数据结构的基本概念", "线性表：核心概念");

    expect(result[0].heading_path.join(" ")).toContain("数据结构的基本概念");
    expect(result.map((source) => source.heading_path.at(-1))).not.toContain("数组");
  });

  it("falls back to the original search order when no direct evidence exists", () => {
    expect(selectLectureSources(sources, "图论", "最短路径")).toEqual(sources.slice(0, 3));
  });
});
