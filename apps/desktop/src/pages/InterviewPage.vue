<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  AudioLines,
  Bot,
  CheckCircle2,
  FileText,
  LoaderCircle,
  Mic,
  MicOff,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Square,
  UserRound,
} from "lucide-vue-next";
import { api } from "@/services/api";
import "@/assets/interview.css";

const route = useRoute();

interface ChatMessage {
  role: "assistant" | "user";
  content: string;
  translation?: string;
  createdAt: string;
  failed?: boolean;
}

interface InterviewReport {
  summary: string;
  scores: Record<string, number>;
  strengths: string[];
  improvements: string[];
  model: string;
  speech_metrics?: Array<Record<string, unknown>>;
  session_id?: number;
  mode?: string;
  demo?: boolean;
}

const mode = ref("专业知识");
const duration = ref(15);
const displayMode = ref(localStorage.getItem("interview.english.display") || "english");
const sessionId = ref<number | null>(null);
const messages = ref<ChatMessage[]>([]);
const report = ref<InterviewReport | null>(null);
const canFinish = ref(false);
const sending = ref(false);
const finishing = ref(false);
const starting = ref(false);
const listening = ref(false);
const speaking = ref(false);
const microphonePaused = ref(false);
const conversationRunning = ref(false);
const error = ref("");
const transcript = ref<HTMLElement | null>(null);
const latestReportAvailable = ref(false);
const latestReportLoading = ref(false);
const demoReportVisible = ref(false);
const demoReportGenerating = ref(false);
const demoAnswer = ref("");
const demoQuestion = "请解释进程和线程的区别，并说明为什么线程切换通常比进程切换开销更小？";

const voiceEnabled = ref(localStorage.getItem("interview.voice.enabled") !== "false");
type VoicePreset = { id: string; label: string; description: string; voice: string; rate: number; pitch: number };
const voicePresets: VoicePreset[] = [
  { id: "steady", label: "自然面试官", description: "聆玉昭超拟人女声，适合专业知识与项目问答", voice: "x5_lingyuzhao_flow", rate: 48, pitch: 46 },
  { id: "friendly", label: "亲和面试官", description: "超拟人女声，适合连续追问与沟通练习", voice: "x6_lingxiaoxuan_pro", rate: 53, pitch: 48 },
  { id: "english", label: "英文面试官", description: "清晰慢速，适合英语口语训练", voice: "catherine", rate: 45, pitch: 50 },
];
const voicePreset = ref(localStorage.getItem("interview.voice.preset") || "steady");
const voiceName = ref(localStorage.getItem("interview.voice.name") || voicePresets[0].voice);
const rate = ref(Number(localStorage.getItem("interview.voice.rate") || "1"));
const pitch = ref(Number(localStorage.getItem("interview.voice.pitch") || "1"));
const volume = ref(Number(localStorage.getItem("interview.voice.volume") || "1"));
const voices = ref<SpeechSynthesisVoice[]>([]);
const recognitionAvailable = ref(false);
const recognitionConfidence = ref<number | null>(null);
const answeredCount = ref(0);
const capabilitiesChecked = ref(false);
const speechCapabilities = ref<{ available: boolean; recognizers: Array<{ culture: string; description: string }> }>({
  available: false,
  recognizers: [],
});
const rtasrAvailable = ref(false);
const speechAssessments = ref<Array<Record<string, unknown>>>([]);

let listeningLoop: Promise<void> | null = null;
let recognitionEpoch = 0;
let speechTimer: number | undefined;
let audioContext: AudioContext | null = null;
let mediaStream: MediaStream | null = null;
let audioSource: MediaStreamAudioSourceNode | null = null;
let audioProcessor: ScriptProcessorNode | null = null;
let removeRtasrTranscript: (() => void) | null = null;
let rtasrListening = false;
let rtasrTranscript = "";
let pcmQueue = new Uint8Array(0);
let pcmAnswerChunks: Uint8Array[] = [];
let pcmAnswerLength = 0;

const active = computed(() => !!sessionId.value && !report.value);
const isEnglishInterview = computed(() => mode.value === "英语口语");
const culture = computed(() => (mode.value === "英语口语" ? "en-US" : "zh-CN"));
const speechAverage = (key: string): number | null => {
  const values = (report.value?.speech_metrics || []).map((item) => Number(item[key])).filter((value) => Number.isFinite(value));
  return values.length ? Math.round(values.reduce((sum, value) => sum + value, 0) / values.length) : null;
};
const endActionLabel = computed(() => canFinish.value ? "结束并生成报告" : "结束面试");
const interviewStatus = computed(() => {
  if (finishing.value) return canFinish.value
    ? { label: "正在生成复试报告", detail: "正在汇总本轮表现与改进建议", className: "processing" }
    : { label: "正在结束本轮面试", detail: "正在停止收音并保存本轮记录", className: "processing" };
  if (microphonePaused.value) return { label: "麦克风已暂停", detail: "恢复后将继续自动聆听", className: "paused" };
  if (speaking.value) return { label: "面试官正在提问", detail: "播报结束后会自动开始收音", className: "speaking" };
  if (sending.value) return { label: "Agent 正在分析回答", detail: "正在结合本轮内容组织追问", className: "processing" };
  if (listening.value) return { label: "正在聆听你的回答", detail: "请直接作答，停顿后将自动提交", className: "listening" };
  return { label: "正在准备下一轮", detail: "麦克风将自动继续工作", className: "ready" };
});
const availableVoicePresets = computed(() =>
  isEnglishInterview.value ? voicePresets : voicePresets.filter((preset) => preset.id !== "english"),
);
const voicePresetOptions = computed(() => availableVoicePresets.value.map((preset) => ({ label: preset.label, value: preset.id })));

function applyVoicePreset(id: string) {
  const preset = availableVoicePresets.value.find((item) => item.id === id) || availableVoicePresets.value[0];
  voicePreset.value = preset.id;
  voiceName.value = preset.voice;
  rate.value = preset.rate / 50;
  pitch.value = preset.pitch / 50;
  persistVoiceSettings();
}

function refreshVoices() {
  voices.value = window.speechSynthesis?.getVoices() || [];
  if (!voices.value.length) return;
  if (!voices.value.some((voice) => voice.name === voiceName.value)) {
    const localized = voices.value.find((voice) => voice.lang.toLowerCase().startsWith(culture.value.slice(0, 2).toLowerCase()));
    voiceName.value = (localized || voices.value[0]).name;
  }
}

function persistVoiceSettings() {
  localStorage.setItem("interview.voice.enabled", String(voiceEnabled.value));
  localStorage.setItem("interview.voice.preset", voicePreset.value);
  localStorage.setItem("interview.voice.name", voiceName.value);
  localStorage.setItem("interview.voice.rate", String(rate.value));
  localStorage.setItem("interview.voice.pitch", String(pitch.value));
  localStorage.setItem("interview.voice.volume", String(volume.value));
}

async function scrollToLatest() {
  await nextTick();
  transcript.value?.scrollTo({ top: transcript.value.scrollHeight, behavior: "smooth" });
}

async function loadLatestReport(): Promise<void> {
  latestReportLoading.value = true;
  try {
    const result = (await api.get("/interviews/latest-report", { timeout: 10_000 })).data;
    latestReportAvailable.value = Boolean(result.available);
  } catch {
    latestReportAvailable.value = false;
  } finally {
    latestReportLoading.value = false;
  }
}

async function viewLatestReport(): Promise<void> {
  latestReportLoading.value = true;
  try {
    const result = (await api.get("/interviews/latest-report", { timeout: 10_000 })).data;
    if (!result.available) { latestReportAvailable.value = false; return; }
    report.value = result;
    sessionId.value = null;
    mode.value = result.mode || "专业知识";
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "报告暂时无法读取";
  } finally {
    latestReportLoading.value = false;
  }
}

async function generateDemoReport(): Promise<void> {
  if (!demoAnswer.value.trim()) { error.value = "请先填写示例回答"; return; }
  demoReportGenerating.value = true;
  error.value = "";
  try {
    const result = (await api.post("/interviews/demo-report", { answer: demoAnswer.value.trim() }, { timeout: 45_000 })).data;
    report.value = result;
    sessionId.value = null;
    mode.value = "专业知识";
    demoReportVisible.value = false;
    latestReportAvailable.value = true;
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "中文示例报告生成失败";
  } finally {
    demoReportGenerating.value = false;
  }
}


function timeLabel(): string {
  return new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function recordServiceEvent(
  service: string,
  operation: string,
  summary: string,
  durationMs: number,
  metadata: Record<string, string | number | boolean> = {},
  status: "completed" | "failed" = "completed",
): void {
  void api.post("/ai/service-events", {
    service,
    operation,
    summary,
    status,
    duration_ms: Math.max(0, Math.round(durationMs)),
    metadata,
  }, { timeout: 5_000 }).catch(() => undefined);
}

function syncRecognitionAvailability() {
  recognitionAvailable.value = Boolean(
    window.yantu
    && (rtasrAvailable.value || (speechCapabilities.value.available
      && speechCapabilities.value.recognizers.some((item) => item.culture === culture.value))),
  );
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

async function playPcmAudio(audio: string, sampleRate: number, playbackRate: number, outputVolume: number, encoding: "pcm_s16le" | "mp3" = "pcm_s16le"): Promise<void> {
  const bytes = Uint8Array.from(atob(audio), (char) => char.charCodeAt(0));
  const context = audioContext || new AudioContext({ sampleRate });
  if (context.state === "suspended") await context.resume();
  const buffer = encoding === "mp3"
    ? await context.decodeAudioData(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength))
    : context.createBuffer(1, Math.floor(bytes.length / 2), sampleRate);
  if (encoding === "pcm_s16le") {
    const channel = buffer.getChannelData(0);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let index = 0; index < channel.length; index += 1) channel[index] = view.getInt16(index * 2, true) / 32768;
  }
  await new Promise<void>((resolve) => {
    const source = context.createBufferSource();
    const gain = context.createGain();
    source.buffer = buffer;
    source.playbackRate.value = Math.max(.5, Math.min(2, playbackRate));
    gain.gain.value = Math.max(0, Math.min(1, outputVolume));
    source.connect(gain);
    gain.connect(context.destination);
    source.onended = () => resolve();
    source.start();
  });
  if (!audioContext) await context.close();
}

async function speak(content: string): Promise<void> {
  if (!voiceEnabled.value) return Promise.resolve();
  persistVoiceSettings();
  speaking.value = true;
  try {
    if (window.yantu && typeof window.yantu.synthesizeTts === "function") {
      const startedAt = performance.now();
      try {
        const preset = voicePresets.find((item) => item.id === voicePreset.value) || voicePresets[0];
        const result = await window.yantu.synthesizeTts({
          text: content,
          culture: culture.value,
          voice: culture.value === "en-US" ? "catherine" : preset.voice,
          rate: preset.rate,
          pitch: preset.pitch,
          volume: Math.round(volume.value * 100),
        });
        await playPcmAudio(result.audio, result.sampleRate, 1, volume.value, result.encoding);
        recordServiceEvent("online_speech", "speech_synthesis", "面试官语音合成与播放完成", performance.now() - startedAt, {
          culture: culture.value,
          voice: culture.value === "en-US" ? "english_preset" : voicePreset.value,
          sample_rate: result.sampleRate,
        });
        return;
      } catch (caught) {
        recordServiceEvent("online_speech", "speech_synthesis", "面试官语音合成未完成", performance.now() - startedAt, {
          culture: culture.value,
        }, "failed");
        error.value = caught instanceof Error ? caught.message : "在线语音合成服务暂不可用";
        return;
      }
    }
    if (!window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    await new Promise<void>((resolve) => {
      let settled = false;
      const complete = () => {
        if (settled) return;
        settled = true;
        window.clearTimeout(speechTimer);
        resolve();
      };
      const utterance = new SpeechSynthesisUtterance(content);
      utterance.rate = rate.value;
      utterance.pitch = pitch.value;
      utterance.volume = volume.value;
      utterance.lang = culture.value;
      utterance.voice = voices.value.find((voice) => voice.name === voiceName.value)
        || voices.value.find((voice) => voice.lang.startsWith(culture.value.slice(0, 2)))
        || null;
      utterance.onend = complete;
      utterance.onerror = complete;
      speechTimer = window.setTimeout(complete, Math.min(45_000, Math.max(8_000, content.length * 260)));
      window.speechSynthesis.speak(utterance);
    });
  } finally {
    speaking.value = false;
  }
}

function appendPcmChunk(chunk: Uint8Array) {
  pcmAnswerChunks.push(chunk);
  pcmAnswerLength += chunk.length;
  const merged = new Uint8Array(pcmQueue.length + chunk.length);
  merged.set(pcmQueue);
  merged.set(chunk, pcmQueue.length);
  pcmQueue = merged;
  while (pcmQueue.length >= 1280) {
    window.yantu?.sendRtasrAudio(pcmQueue.slice(0, 1280).buffer);
    pcmQueue = pcmQueue.slice(1280);
  }
}

function takeAnswerAudio(): string {
  const bytes = new Uint8Array(pcmAnswerLength);
  let offset = 0;
  for (const chunk of pcmAnswerChunks) { bytes.set(chunk, offset); offset += chunk.length; }
  pcmAnswerChunks = [];
  pcmAnswerLength = 0;
  let binary = "";
  for (let index = 0; index < bytes.length; index += 1) binary += String.fromCharCode(bytes[index]);
  return btoa(binary);
}

async function ensureRtasrCapture(): Promise<void> {
  if (audioProcessor && mediaStream) return;
  mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true } });
  audioContext = new AudioContext({ sampleRate: 16000 });
  audioSource = audioContext.createMediaStreamSource(mediaStream);
  audioProcessor = audioContext.createScriptProcessor(1024, 1, 1);
  audioProcessor.onaudioprocess = (event) => {
    if (!rtasrListening) return;
    const samples = event.inputBuffer.getChannelData(0);
    const sourceRate = audioContext?.sampleRate || 16000;
    const ratio = sourceRate / 16000;
    const outputLength = Math.max(1, Math.floor(samples.length / ratio));
    const pcm = new Uint8Array(outputLength * 2);
    const view = new DataView(pcm.buffer);
    for (let index = 0; index < outputLength; index += 1) {
      const start = Math.floor(index * ratio);
      const end = Math.min(samples.length, Math.max(start + 1, Math.floor((index + 1) * ratio)));
      let sum = 0;
      for (let source = start; source < end; source += 1) sum += samples[source];
      const value = Math.max(-1, Math.min(1, sum / (end - start)));
      view.setInt16(index * 2, value < 0 ? value * 0x8000 : value * 0x7fff, true);
    }
    appendPcmChunk(pcm);
  };
  audioSource.connect(audioProcessor);
  audioProcessor.connect(audioContext.destination);
}

async function stopRtasrCapture(): Promise<void> {
  rtasrListening = false;
  pcmQueue = new Uint8Array(0);
  await window.yantu?.stopRtasr();
  audioProcessor?.disconnect();
  audioSource?.disconnect();
  mediaStream?.getTracks().forEach((track) => track.stop());
  await audioContext?.close();
  audioProcessor = null;
  audioSource = null;
  mediaStream = null;
  audioContext = null;
}

async function startRtasrListening(): Promise<void> {
  if (!window.yantu || !rtasrAvailable.value) return;
  await ensureRtasrCapture();
  await window.yantu.startRtasr(culture.value);
  rtasrTranscript = "";
  pcmAnswerChunks = [];
  pcmAnswerLength = 0;
  rtasrListening = true;
  listening.value = true;
}

async function handleRtasrTranscript(value: { text: string; final: boolean; confidence: number }): Promise<void> {
  if (!rtasrListening || !shouldListen(recognitionEpoch)) return;
  rtasrTranscript = value.text;
  recognitionConfidence.value = Math.round(value.confidence * 100);
  if (!value.final || !rtasrTranscript.trim() || sending.value) return;
  const content = rtasrTranscript.trim();
  rtasrTranscript = "";
  rtasrListening = false;
  listening.value = false;
  const audio = takeAnswerAudio();
  await window.yantu?.stopRtasr();
  recordServiceEvent("online_speech", "speech_transcription", "实时语音转写完成并形成一轮回答", 0, {
    culture: culture.value,
    confidence: recognitionConfidence.value ?? 0,
  });
  if (audio && window.yantu && typeof window.yantu.assessSpeech === "function") {
    const assessmentStartedAt = performance.now();
    try {
      speechAssessments.value.push(await window.yantu.assessSpeech({ audio, text: content, culture: culture.value }));
      recordServiceEvent("online_speech", "speech_assessment", "本轮回答语音测评完成", performance.now() - assessmentStartedAt, {
        culture: culture.value,
      });
    } catch {
      recordServiceEvent("online_speech", "speech_assessment", "本轮回答语音测评未完成", performance.now() - assessmentStartedAt, {
        culture: culture.value,
      }, "failed");
    }
  }
  await submitAnswer(content);
  if (shouldListen(recognitionEpoch)) await wait(250);
  if (shouldListen(recognitionEpoch)) void startRtasrListening();
}

async function start() {
  if (!recognitionAvailable.value) {
    error.value = culture.value === "en-US"
      ? "实时英语语音转写暂不可用，请检查网络或语音服务配置"
      : "实时中文语音转写暂不可用，请检查麦克风、网络或语音服务配置";
    return;
  }
  starting.value = true;
  error.value = "";
  refreshVoices();
  microphonePaused.value = false;
  answeredCount.value = 0;
  speechAssessments.value = [];
  recognitionConfidence.value = null;
  try {
    const result = (
      await api.post("/interviews", {
        mode: mode.value,
        duration_minutes: duration.value,
      }, { timeout: 45_000 })
    ).data;
    sessionId.value = result.id;
    conversationRunning.value = true;
    const question = isEnglishInterview.value ? (result.question_en || result.question) : (result.question_zh || result.question);
    messages.value = [{
      role: "assistant",
      content: question,
      translation: isEnglishInterview.value ? result.question_zh : undefined,
      createdAt: timeLabel(),
    }];
    await scrollToLatest();
    await speak(question);
    if (rtasrAvailable.value) await startRtasrListening();
    else startListeningLoop();
  } catch (caught) {
    conversationRunning.value = false;
    error.value = caught instanceof Error ? caught.message : "复试模拟 Agent 启动失败";
  } finally {
    starting.value = false;
  }
}

async function submitAnswer(content: string): Promise<void> {
  if (!sessionId.value || !content || sending.value) return;
  const answeringSessionId = sessionId.value;
  sending.value = true;
  error.value = "";
  const userMessage: ChatMessage = { role: "user", content, createdAt: timeLabel() };
  messages.value.push(userMessage);
  await scrollToLatest();
  try {
    const result = (
      await api.post(`/interviews/${answeringSessionId}/answer`, { answer: content }, { timeout: 45_000 })
    ).data;
    if (sessionId.value !== answeringSessionId || !conversationRunning.value) return;
    const followUp = isEnglishInterview.value ? (result.follow_up_en || result.follow_up) : (result.follow_up_zh || result.follow_up);
    messages.value.push({
      role: "assistant",
      content: followUp,
      translation: isEnglishInterview.value ? result.follow_up_zh : undefined,
      createdAt: timeLabel(),
    });
    canFinish.value = result.can_finish;
    answeredCount.value = result.answered;
    await scrollToLatest();
    await speak(followUp);
  } catch (caught) {
    userMessage.failed = true;
    microphonePaused.value = true;
    error.value = `${caught instanceof Error ? caught.message : "复试模拟 Agent 追问失败"}，麦克风已暂停，可恢复后重新回答`;
  } finally {
    sending.value = false;
  }
}

function shouldListen(epoch: number): boolean {
  return Boolean(
    window.yantu
    && recognitionAvailable.value
    && conversationRunning.value
    && active.value
    && !microphonePaused.value
    && !finishing.value
    && epoch === recognitionEpoch,
  );
}

async function runListeningLoop(epoch: number): Promise<void> {
  let consecutiveFailures = 0;
  while (shouldListen(epoch)) {
    listening.value = true;
    try {
      const result = await window.yantu!.recognizeSpeech({ culture: culture.value, timeoutSeconds: 45 });
      listening.value = false;
      if (!shouldListen(epoch)) break;
      const content = result.text.trim();
      if (content) {
        consecutiveFailures = 0;
        error.value = "";
        recognitionConfidence.value = Math.round(result.confidence * 100);
        await submitAnswer(content);
        await wait(250);
      } else {
        await wait(160);
      }
    } catch (caught) {
      listening.value = false;
      if (!shouldListen(epoch)) break;
      consecutiveFailures += 1;
      if (consecutiveFailures >= 3) {
        microphonePaused.value = true;
        error.value = "麦克风连续识别失败，已暂停收音；检查麦克风后点击恢复";
        break;
      }
      error.value = caught instanceof Error ? caught.message : "麦克风识别失败，正在自动重试";
      await wait(800);
    }
  }
}

function startListeningLoop() {
  if (listeningLoop || !shouldListen(recognitionEpoch)) return;
  const epoch = recognitionEpoch;
  listeningLoop = runListeningLoop(epoch).finally(() => {
    listening.value = false;
    listeningLoop = null;
    if (shouldListen(recognitionEpoch)) startListeningLoop();
  });
}

async function toggleMicrophone() {
  if (microphonePaused.value) {
    microphonePaused.value = false;
    error.value = "";
    recognitionEpoch += 1;
    if (rtasrAvailable.value) void startRtasrListening();
    else startListeningLoop();
    return;
  }
  microphonePaused.value = true;
  recognitionEpoch += 1;
  await window.yantu?.cancelSpeechRecognition();
  if (rtasrAvailable.value) {
    rtasrListening = false;
    await window.yantu?.stopRtasr();
  }
  listening.value = false;
}

async function finish() {
  if (!sessionId.value || finishing.value) return;
  finishing.value = true;
  error.value = "";
  conversationRunning.value = false;
  recognitionEpoch += 1;
  await window.yantu?.cancelSpeechRecognition();
  if (rtasrAvailable.value) await stopRtasrCapture();
  window.speechSynthesis?.cancel();
  window.clearTimeout(speechTimer);
  speaking.value = false;
  try {
    report.value = (await api.post(`/interviews/${sessionId.value}/finish`, { speech_metrics: speechAssessments.value }, { timeout: 45_000 })).data;
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "复试报告生成失败";
    conversationRunning.value = true;
    microphonePaused.value = false;
    recognitionEpoch += 1;
    if (rtasrAvailable.value) void startRtasrListening();
    else startListeningLoop();
  } finally {
    finishing.value = false;
    listening.value = false;
  }
}

async function cancelInterview() {
  if (!sessionId.value || finishing.value) return;
  const cancellingSessionId = sessionId.value;
  finishing.value = true;
  error.value = "";
  conversationRunning.value = false;
  recognitionEpoch += 1;
  await window.yantu?.cancelSpeechRecognition();
  if (rtasrAvailable.value) await stopRtasrCapture();
  window.speechSynthesis?.cancel();
  window.clearTimeout(speechTimer);
  speaking.value = false;
  try {
    await api.post(`/interviews/${cancellingSessionId}/cancel`, undefined, { timeout: 15_000 });
    reset();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "结束复试模拟失败";
    conversationRunning.value = true;
    microphonePaused.value = false;
    recognitionEpoch += 1;
    if (rtasrAvailable.value) void startRtasrListening();
    else startListeningLoop();
  } finally {
    finishing.value = false;
    listening.value = false;
  }
}

async function endInterview() {
  if (canFinish.value) await finish();
  else await cancelInterview();
}

function reset() {
  conversationRunning.value = false;
  recognitionEpoch += 1;
  void window.yantu?.cancelSpeechRecognition();
  if (rtasrAvailable.value) void stopRtasrCapture();
  window.speechSynthesis?.cancel();
  sessionId.value = null;
  messages.value = [];
  report.value = null;
  canFinish.value = false;
  answeredCount.value = 0;
  microphonePaused.value = false;
  recognitionConfidence.value = null;
  error.value = "";
}

function loadLiveCaptureScene() {
  sessionId.value = -1;
  report.value = null;
  mode.value = "专业知识";
  conversationRunning.value = true;
  microphonePaused.value = true;
  canFinish.value = true;
  answeredCount.value = 2;
  recognitionConfidence.value = 96;
  const base = Date.now();
  const stamp = (offset: number) => new Date(base + offset).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  messages.value = [
    {
      role: "assistant",
      content: "请结合操作系统的资源管理机制，解释进程和线程的区别，并说明为什么线程切换通常比进程切换开销更小？",
      createdAt: stamp(-180_000),
    },
    {
      role: "user",
      content: "进程是资源分配和保护的基本单位，通常拥有独立的虚拟地址空间、文件描述符和安全边界；线程是进程内部的执行与调度单位，同一进程中的线程共享代码段、堆和打开的文件，但各自保留寄存器、程序计数器和栈。线程切换不需要更换完整地址空间和大部分资源上下文，因此页表、TLB及缓存状态变化更少，开销通常低于进程切换。",
      createdAt: stamp(-132_000),
    },
    {
      role: "assistant",
      content: "回答比较完整。请继续说明：既然线程共享资源能够降低通信成本，为什么高可靠服务仍会使用多进程架构？",
      createdAt: stamp(-96_000),
    },
    {
      role: "user",
      content: "共享资源提高了通信效率，也放大了故障和并发风险。线程访问共享状态时需要处理竞态、锁竞争和死锁，一个线程发生严重错误还可能影响整个进程。多进程虽然通信和切换成本更高，但地址空间隔离更强，可以把故障限制在单个工作进程中，并通过权限分离提升安全性。因此浏览器、数据库和服务端工作进程常用多进程保证隔离，再在进程内部使用多线程提高并发效率。",
      createdAt: stamp(-42_000),
    },
    {
      role: "assistant",
      content: "很好，你已经从性能、并发控制和故障隔离三个角度完成了比较。下一题将结合 Linux 调度机制继续追问。",
      createdAt: stamp(-8_000),
    },
  ];
  void scrollToLatest();
}

onMounted(async () => {
  if (import.meta.env.DEV && route.query.capture === "live") {
    loadLiveCaptureScene();
    capabilitiesChecked.value = true;
    return;
  }
  if (!availableVoicePresets.value.some((preset) => preset.id === voicePreset.value)) applyVoicePreset("steady");
  refreshVoices();
  window.speechSynthesis?.addEventListener("voiceschanged", refreshVoices);
  if (window.yantu) {
    speechCapabilities.value = await window.yantu.getSpeechCapabilities();
    if (typeof window.yantu.testRtasr === "function") {
      try {
        await window.yantu.testRtasr();
        rtasrAvailable.value = true;
      } catch {
        rtasrAvailable.value = false;
      }
    }
    if (typeof window.yantu.onRtasrTranscript === "function") {
      removeRtasrTranscript = window.yantu.onRtasrTranscript((value) => { void handleRtasrTranscript(value); });
    }
  }
  void loadLatestReport();
  syncRecognitionAvailability();
  capabilitiesChecked.value = true;
});
watch(mode, () => {
  if (isEnglishInterview.value) displayMode.value = "english";
  if (isEnglishInterview.value && voicePreset.value !== "english") applyVoicePreset("english");
  if (!isEnglishInterview.value && voicePreset.value === "english") applyVoicePreset("steady");
  syncRecognitionAvailability();
});
watch(displayMode, (value) => localStorage.setItem("interview.english.display", value));
onBeforeUnmount(() => {
  conversationRunning.value = false;
  recognitionEpoch += 1;
  persistVoiceSettings();
  window.clearTimeout(speechTimer);
  window.speechSynthesis?.cancel();
  window.speechSynthesis?.removeEventListener("voiceschanged", refreshVoices);
  removeRtasrTranscript?.();
  void window.yantu?.cancelSpeechRecognition();
  if (rtasrAvailable.value) void stopRtasrCapture();
});
</script>

<template>
  <div class="page-stack interview-page" data-testid="page-interview">
    <header class="page-heading">
      <div>
        <p class="eyebrow">复试模拟 Agent</p>
        <h1>复试模拟</h1>
        <p>专业知识、项目介绍与英语口语实时对话，完成后生成八维评价。</p>
      </div>
    </header>

    <a-alert v-if="error" type="error" show-icon closable :message="error" @close="error = ''" />

    <section v-if="report" class="interview-report">
      <a-result status="success" :title="report.demo ? '中文知识问答报告已生成' : '模拟复试已完成'" :sub-title="report.summary" />
      <div class="report-scores">
        <div v-for="(score, label) in report.scores" :key="label">
          <span>{{ label }}</span><a-progress type="circle" :percent="score" :size="76" />
        </div>
      </div>
      <div class="report-columns">
        <article>
          <h2>表现优势</h2>
          <p v-for="item in report.strengths" :key="item"><CheckCircle2 :size="14" />{{ item }}</p>
        </article>
        <article>
          <h2>改进建议</h2>
          <p v-for="item in report.improvements" :key="item">{{ item }}</p>
          <a-button type="primary" href="#/plan">加入复习计划</a-button>
        </article>
        <article v-if="report.speech_metrics?.length">
          <h2>语音测评</h2>
          <p>已完成 {{ report.speech_metrics.length }} 段语音测评</p>
          <p v-if="speechAverage('fluency') !== null">平均流畅度 {{ speechAverage('fluency') }}</p>
          <p v-if="speechAverage('accuracy') !== null">平均准确度 {{ speechAverage('accuracy') }}</p>
          <p v-if="speechAverage('completeness') !== null">平均完整度 {{ speechAverage('completeness') }}</p>
        </article>
      </div>
      <a-button class="interview-reset" @click="reset"><RotateCcw :size="15" />再来一轮</a-button>
    </section>

    <section v-else-if="!sessionId" class="interview-setup">
      <div>
        <h2>开始一轮模拟复试</h2>
        <a-form layout="vertical">
          <a-form-item label="面试类型">
            <a-segmented v-model:value="mode" block :options="['专业知识', '项目介绍', '英语口语']" />
          </a-form-item>
          <a-form-item label="时长">
            <a-slider v-model:value="duration" :min="5" :max="60" :step="5" />
            <span>{{ duration }} 分钟</span>
          </a-form-item>
          <a-form-item v-if="isEnglishInterview" label="问题展示">
            <a-segmented
              v-model:value="displayMode"
              block
              :options="[{ label: '仅英语', value: 'english' }, { label: '中英双语', value: 'bilingual' }]"
            />
            <small class="bilingual-hint">面试官始终使用英语播报；双语模式同时显示 Agent 生成的中文问题底稿。</small>
          </a-form-item>
          <div class="interview-voice-row">
            <span><AudioLines :size="15" />面试官语音播报</span>
            <a-switch v-model:checked="voiceEnabled" />
          </div>
          <div v-if="voiceEnabled" class="voice-control-grid">
            <label class="voice-preset-field">
              <span>面试官音色预设</span>
              <a-select v-model:value="voicePreset" :options="voicePresetOptions" @change="applyVoicePreset" />
              <small>{{ (voicePresets.find((item) => item.id === voicePreset) || voicePresets[0]).description }}</small>
            </label>
            <label><span>音量 {{ Math.round(volume * 100) }}%</span><a-slider v-model:value="volume" :min="0" :max="1" :step="0.1" /></label>
          </div>
          <div class="microphone-readiness" :class="{ ready: recognitionAvailable, unavailable: capabilitiesChecked && !recognitionAvailable }">
            <Mic v-if="recognitionAvailable" :size="15" />
            <MicOff v-else :size="15" />
            <span>{{ !capabilitiesChecked ? '正在检查麦克风与实时语音转写' : recognitionAvailable ? '麦克风已就绪，开始后将自动持续聆听' : '当前语言的实时语音转写不可用' }}</span>
          </div>
          <a-button type="primary" size="large" block :loading="starting" :disabled="!capabilitiesChecked || !recognitionAvailable" @click="start">
            <Sparkles :size="16" />开始模拟
          </a-button>
        </a-form>
      </div>
      <aside>
        <Bot :size="34" /><strong>AI 面试官已就绪</strong>
        <p>{{ recognitionAvailable ? '开始后自动完成提问、收音、追问与记录' : '请检查网络、麦克风权限和语音服务配置' }}</p>
        <a-button v-if="latestReportAvailable" type="link" :loading="latestReportLoading" @click="viewLatestReport"><FileText :size="15" />查看最近报告</a-button>
        <a-button type="link" @click="demoReportVisible = true"><Sparkles :size="15" />生成中文示例报告</a-button>
      </aside>
    </section>

    <section v-else-if="active" class="interview-room">
      <header>
        <div>
          <span>模拟面试 · {{ mode }}</span>
          <small>{{ interviewStatus.label }}</small>
        </div>
        <div class="interview-session-actions">
          <span>已回答 {{ answeredCount }} 轮</span>
          <a-popconfirm
            :title="canFinish ? '结束并生成复试报告？' : '结束本轮模拟？'"
            :description="canFinish ? 'Agent 将根据当前完整记录生成八维评价。' : '当前回答不足两轮，结束后不会生成评价报告。'"
            :ok-text="canFinish ? '结束并生成' : '确认结束'"
            cancel-text="继续面试"
            @confirm="endInterview"
          >
            <a-button :danger="!canFinish" :loading="finishing">
              <Square v-if="!canFinish" :size="13" />{{ endActionLabel }}
            </a-button>
          </a-popconfirm>
        </div>
      </header>
      <main ref="transcript">
        <article v-for="(message, index) in messages" :key="index" :class="message.role">
          <div><Bot v-if="message.role === 'assistant'" :size="16" /><UserRound v-else :size="15" /></div>
          <section class="interview-message">
            <header><strong>{{ message.role === 'assistant' ? '面试官' : '我的回答' }}</strong><time>{{ message.createdAt }}</time></header>
            <p>{{ message.content }}</p>
            <p v-if="message.role === 'assistant' && isEnglishInterview && displayMode === 'bilingual' && message.translation" class="interview-translation">
              <span>中文</span>{{ message.translation }}
            </p>
            <small v-if="message.failed">本轮回答未送达，请恢复麦克风后重新回答</small>
          </section>
        </article>
        <article v-if="sending" class="assistant pending">
          <div><LoaderCircle :size="16" /></div>
          <section class="interview-message"><header><strong>面试官</strong></header><p>正在分析回答并组织下一轮追问…</p></section>
        </article>
      </main>
      <footer class="interview-live-bar" :class="interviewStatus.className">
        <div class="live-voice-indicator">
          <LoaderCircle v-if="sending || finishing" :size="19" />
          <AudioLines v-else-if="speaking" :size="19" />
          <MicOff v-else-if="microphonePaused" :size="19" />
          <Mic v-else :size="19" />
        </div>
        <div class="live-voice-copy"><strong>{{ interviewStatus.label }}</strong><span>{{ interviewStatus.detail }}</span></div>
        <div class="live-voice-meta">
          <span v-if="recognitionConfidence !== null">上轮识别 {{ recognitionConfidence }}%</span>
          <button :disabled="finishing" @click="toggleMicrophone">
            <Play v-if="microphonePaused" :size="14" />
            <Pause v-else :size="14" />
            {{ microphonePaused ? '恢复收音' : '暂停收音' }}
          </button>
        </div>
      </footer>
    </section>

    <a-modal v-model:open="demoReportVisible" title="生成中文知识问答报告" ok-text="生成报告" cancel-text="取消" :confirm-loading="demoReportGenerating" @ok="generateDemoReport">
      <div class="demo-question"><strong>面试官问题</strong><p>{{ demoQuestion }}</p></div>
      <a-textarea v-model:value="demoAnswer" :rows="7" placeholder="输入你的回答，Agent 将据此生成八维报告" />
    </a-modal>
  </div>
</template>
