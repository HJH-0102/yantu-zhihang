import MarkdownIt from "markdown-it";
import katex from "katex";
import "katex/dist/katex.min.css";

// Assistant responses may contain collapsible explanation blocks. Markdown-it
// escapes HTML by default, which makes <details>/<summary> appear as literal
// text in the chat. Keep the allowed presentation tags while removing active
// content before assigning the result to v-html.
const renderer = new MarkdownIt({ html: true, linkify: false, breaks: true });

function sanitizeAssistantMarkup(source: string): string {
  return source
    .replace(/<\/?(?:script|style|iframe|object|embed|form)(?:\s[^>]*)?>[\s\S]*?<\/?(?:script|style|iframe|object|embed|form)>/gi, "")
    .replace(/\son[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, "")
    .replace(/javascript\s*:/gi, "");
}

function escapeHtml(source: string): string {
  return source
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderMath(latex: string, displayMode: boolean): string {
  try {
    return katex.renderToString(latex.trim(), {
      displayMode,
      output: "htmlAndMathml",
      strict: "warn",
      throwOnError: true,
      trust: false,
    });
  } catch {
    return `<code class="assistant-math-invalid">${escapeHtml(latex)}</code>`;
  }
}

function tokenizeMath(source: string): { markdown: string; replacements: Array<[string, string]> } {
  const replacements: Array<[string, string]> = [];
  const register = (latex: string, displayMode: boolean): string => {
    const marker = `KATEXMARKER${replacements.length}END`;
    const rendered = renderMath(latex, displayMode);
    replacements.push([marker, displayMode ? `<div class="assistant-math assistant-math-display">${rendered}</div>` : `<span class="assistant-math">${rendered}</span>`]);
    return marker;
  };
  const transform = (part: string): string => part
    .replace(/\\\[([\s\S]*?)\\\]/g, (_all, latex: string) => `\n\n${register(latex, true)}\n\n`)
    .replace(/\$\$([\s\S]*?)\$\$/g, (_all, latex: string) => `\n\n${register(latex, true)}\n\n`)
    .replace(/\\\(([\s\S]*?)\\\)/g, (_all, latex: string) => register(latex, false))
    .replace(/(^|[^\\$])\$([^\n$]+?)\$/g, (_all, prefix: string, latex: string) => `${prefix}${register(latex, false)}`);

  // Code examples may contain dollar signs and backslashes; leave fenced and
  // inline code intact instead of treating it as a mathematical expression.
  const markdown = source
    .split(/(```[\s\S]*?```)/g)
    .map((fenced, fencedIndex) => {
      if (fencedIndex % 2 === 1) return fenced;
      return fenced.split(/(`[^`\n]+`)/g).map((part, inlineIndex) => inlineIndex % 2 === 1 ? part : transform(part)).join("");
    })
    .join("");
  return { markdown, replacements };
}

export function hasRenderableAssistantContent(content?: string, streaming = false, error?: string): boolean {
  return Boolean(content?.trim() || streaming || error);
}

export function renderAssistantMarkdown(content: string): string {
  const { markdown, replacements } = tokenizeMath(sanitizeAssistantMarkup(content || ""));
  let html = renderer.render(markdown);
  for (const [marker, rendered] of replacements) html = html.replaceAll(marker, rendered);
  return html;
}
