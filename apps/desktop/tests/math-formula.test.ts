import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import MathFormula from "@/components/MathFormula.vue";

describe("MathFormula", () => {
  it("renders LaTeX operators with KaTeX", () => {
    const wrapper = mount(MathFormula, {
      props: { latex: String.raw`ASL=\sum_{i=1}^{n}P_iC_i` },
    });

    expect(wrapper.find(".katex").exists()).toBe(true);
    expect(wrapper.find(".katex-html").text()).toContain("∑");
    expect(wrapper.find(".math-formula__source").exists()).toBe(false);
  });

  it("falls back to the source for invalid LaTeX", () => {
    const wrapper = mount(MathFormula, {
      props: { latex: String.raw`\notacommand{` },
    });

    expect(wrapper.find(".katex").exists()).toBe(false);
    expect(wrapper.find(".math-formula__source").text()).toBe(String.raw`\notacommand{`);
    expect(wrapper.text()).toContain("公式暂无法渲染");
  });
});
