export interface CourseWorkspaceSource {
  title: string;
  document_id: number;
  heading_path: string[];
  excerpt: string;
  source_url?: string;
}

function normalize(value: string): string {
  return value
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\s\u3000\-_.:：;；,，、/\\|()[\]{}<>《》"'“”‘’!！?？]/g, "");
}

function lessonKeyword(title: string): string {
  return normalize(title.replace(/^\s*第?\d+(?:\.\d+)*[、.．\s-]*/, ""));
}

function sourceText(source: CourseWorkspaceSource): string {
  return normalize([source.title, ...source.heading_path, source.excerpt].join(" "));
}

function matches(text: string, keyword: string): boolean {
  return keyword.length >= 3 && text.includes(keyword);
}

/**
 * Keeps the lecture view grounded in the selected lesson. The resources view
 * deliberately continues to show the original hybrid-search result set.
 */
export function selectLectureSources(
  sources: CourseWorkspaceSource[],
  lessonTitle?: string,
  pointName?: string,
  limit = 4,
): CourseWorkspaceSource[] {
  const lesson = lessonKeyword(lessonTitle || "");
  const point = normalize(pointName || "");
  const ranked = sources
    .map((source, index) => {
      const text = sourceText(source);
      const heading = normalize([source.title, ...source.heading_path].join(" "));
      const score = (matches(heading, lesson) ? 8 : matches(text, lesson) ? 6 : 0)
        + (matches(heading, point) ? 4 : matches(text, point) ? 2 : 0);
      return { source, index, score };
    })
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score || a.index - b.index)
    .map((item) => item.source);

  return (ranked.length ? ranked : sources).slice(0, limit);
}
