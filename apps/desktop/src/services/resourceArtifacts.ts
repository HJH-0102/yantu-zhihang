export interface ResourceManifest {
  schema_version: string;
  kind: string;
  renderer: string;
  estimated_minutes: number;
  assets: Array<Record<string, unknown>>;
  accessibility: Record<string, unknown>;
  generation: Record<string, unknown>;
}

export interface AudioReviewSegment {
  speaker: string;
  title: string;
  text: string;
  key_point: string;
}

export interface AudioReviewArtifact {
  summary: string;
  voice: string;
  segments: AudioReviewSegment[];
  keyTakeaways: string[];
}

export interface ReviewDeckSlide {
  type: "cover" | "objectives" | "concept" | "process" | "comparison" | "example" | "pitfall" | "summary" | "quiz";
  title: string;
  kicker: string;
  body: string;
  bullets: string[];
  steps: string[];
  visual: {
    kind: "flow" | "comparison" | "layers" | "timeline" | "matrix" | "formula" | "input_output" | "";
    title: string;
    nodes: Array<{
      label: string;
      detail: string;
      tone: "primary" | "success" | "warning" | "danger";
    }>;
  };
  question: string;
  answer: string;
  speakerNote: string;
}

const deckTypes = new Set<ReviewDeckSlide["type"]>([
  "cover", "objectives", "concept", "process", "comparison", "example", "pitfall", "summary", "quiz",
]);

const deckVisualKinds = new Set<ReviewDeckSlide["visual"]["kind"]>([
  "flow", "comparison", "layers", "timeline", "matrix", "formula", "input_output", "",
]);

const deckVisualTones = new Set<ReviewDeckSlide["visual"]["nodes"][number]["tone"]>([
  "primary", "success", "warning", "danger",
]);

function stringList(value: unknown, limit = 8): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => String(item || "").trim()).filter(Boolean).slice(0, limit);
}

export function resolveResourceManifest(
  content: Record<string, unknown>,
  resourceType: string,
  fallbackRenderer: string,
): ResourceManifest {
  const raw = content.manifest && typeof content.manifest === "object"
    ? content.manifest as Record<string, unknown>
    : {};
  const estimated = Number(raw.estimated_minutes ?? content.estimated_minutes ?? 30);
  return {
    schema_version: String(raw.schema_version || "1.0"),
    kind: String(raw.kind || resourceType),
    renderer: String(raw.renderer || fallbackRenderer),
    estimated_minutes: Number.isFinite(estimated) ? Math.max(1, Math.min(180, Math.round(estimated))) : 30,
    assets: Array.isArray(raw.assets) ? raw.assets.filter((item) => item && typeof item === "object") as Array<Record<string, unknown>> : [],
    accessibility: raw.accessibility && typeof raw.accessibility === "object" ? raw.accessibility as Record<string, unknown> : {},
    generation: raw.generation && typeof raw.generation === "object" ? raw.generation as Record<string, unknown> : {},
  };
}

export function normalizeAudioReview(content: Record<string, unknown>): AudioReviewArtifact {
  const segments = (Array.isArray(content.segments) ? content.segments : [])
    .filter((item) => item && typeof item === "object")
    .map((item, index) => {
      const row = item as Record<string, unknown>;
      return {
        speaker: String(row.speaker || "讲解员").trim(),
        title: String(row.title || `第 ${index + 1} 段`).trim(),
        text: String(row.text || "").trim(),
        key_point: String(row.key_point || "").trim(),
      };
    })
    .filter((item) => item.text)
    .slice(0, 12);
  return {
    summary: String(content.summary || "").trim(),
    voice: ["", "x6_lingfeiyi_pro"].includes(String(content.voice || "").trim())
      ? "x5_lingyuzhao_flow"
      : String(content.voice).trim(),
    segments,
    keyTakeaways: stringList(content.key_takeaways, 8),
  };
}

export function normalizeReviewDeck(content: Record<string, unknown>): ReviewDeckSlide[] {
  return (Array.isArray(content.slides) ? content.slides : [])
    .filter((item) => item && typeof item === "object")
    .map((item, index) => {
      const row = item as Record<string, unknown>;
      const requestedType = String(row.type || "concept") as ReviewDeckSlide["type"];
      const slideType = deckTypes.has(requestedType) ? requestedType : "concept";
      const bullets = stringList(row.bullets, 6);
      const steps = stringList(row.steps, 6);
      const rawVisual = row.visual && typeof row.visual === "object" ? row.visual as Record<string, unknown> : {};
      const requestedKind = String(rawVisual.kind || "") as ReviewDeckSlide["visual"]["kind"];
      let visualNodes = (Array.isArray(rawVisual.nodes) ? rawVisual.nodes : [])
        .filter((node) => node && typeof node === "object")
        .map((node) => {
          const value = node as Record<string, unknown>;
          const requestedTone = String(value.tone || "primary") as ReviewDeckSlide["visual"]["nodes"][number]["tone"];
          return {
            label: String(value.label || "").trim(),
            detail: String(value.detail || "").trim(),
            tone: deckVisualTones.has(requestedTone) ? requestedTone : "primary" as const,
          };
        })
        .filter((node) => node.label)
        .slice(0, 8);
      let visualKind = deckVisualKinds.has(requestedKind) ? requestedKind : "";
      if (!visualNodes.length && slideType !== "cover" && slideType !== "quiz") {
        const fallbackNodes = steps.length ? steps : bullets;
        if (fallbackNodes.length >= 2) {
          visualNodes = fallbackNodes.map((label) => ({ label, detail: "", tone: "primary" as const }));
          visualKind = slideType === "process" ? "flow"
            : slideType === "comparison" || slideType === "pitfall" ? "comparison"
              : slideType === "objectives" ? "matrix" : "layers";
        }
      }
      return {
        type: slideType,
        title: String(row.title || `第 ${index + 1} 页`).trim(),
        kicker: String(row.kicker || "复习要点").trim(),
        body: String(row.body || "").trim(),
        bullets,
        steps,
        visual: {
          kind: visualKind,
          title: String(rawVisual.title || "").trim(),
          nodes: visualNodes,
        },
        question: String(row.question || "").trim(),
        answer: String(row.answer || "").trim(),
        speakerNote: String(row.speaker_note || "").trim(),
      };
    })
    .slice(0, 16);
}

export function pcm16Base64ToFloat32(audio: string): Float32Array {
  const bytes = Uint8Array.from(atob(audio), (char) => char.charCodeAt(0));
  const sampleCount = Math.floor(bytes.byteLength / 2);
  const samples = new Float32Array(sampleCount);
  const view = new DataView(bytes.buffer, bytes.byteOffset, sampleCount * 2);
  for (let index = 0; index < sampleCount; index += 1) {
    samples[index] = view.getInt16(index * 2, true) / 32768;
  }
  return samples;
}
