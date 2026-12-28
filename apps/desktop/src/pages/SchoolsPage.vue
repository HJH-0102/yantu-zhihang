<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "ant-design-vue";
import { BookOpen, Building2, CircleSlash2, Download, ExternalLink, MapPin, RefreshCw, Search, TrendingUp } from "lucide-vue-next";
import { api } from "@/services/api";
import { electronicInformationMajors } from "@/constants/schoolPreferences";
import schoolLogoMap from "@/data/schoolLogos.json";
import "@/assets/schools-directory.css";

const logoFiles = import.meta.glob("../assets/school-logos/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
}) as Record<string, string>;
const failedLogos = reactive(new Set<string>());
function schoolLogo(name: string): string {
  const filename = (schoolLogoMap as Record<string, string>)[name];
  return filename ? logoFiles[`../assets/school-logos/${filename}`] || "" : "";
}

interface ProgramSummary {
  id: number;
  code: string;
  name: string;
  degree_type: string;
  latest_year: number;
  score_line: number;
  admitted_min_score: number;
  admitted_avg_score: number;
  admitted_max_score: number;
  planned_enrollment: number;
  tuition: number;
  record_type: "demo_baseline";
}

interface SchoolDirectoryItem {
  id: number;
  name: string;
  province: string;
  city: string;
  level: string;
  tags: string[];
  program_count: number;
  programs: ProgramSummary[];
  first_program_id: number | null;
}

const router = useRouter();
const route = useRoute();
const search = ref(String(route.query.search || ""));
const majorCode = ref(String(route.query.major || ""));
const loading = ref(false);
const items = ref<SchoolDirectoryItem[]>([]);
const page = ref(1);
const pageSize = 18;
const total = ref(0);
const syncing = ref(false);
const catalog = ref({ year: 2026, source_name: "中国研究生招生信息网硕士专业目录", source_url: "https://yz.chsi.com.cn/zsml/" });

async function load() {
  loading.value = true;
  try {
    const response = await api.get("/schools", {
      params: { search: search.value, major_code: majorCode.value || undefined, page: page.value, page_size: pageSize },
    });
    items.value = response.data.items;
    total.value = response.data.total;
    if (response.data.catalog) catalog.value = response.data.catalog;
  } finally {
    loading.value = false;
  }
}

let timer: number | undefined;
watch([search, majorCode], () => {
  page.value = 1;
  window.clearTimeout(timer);
  timer = window.setTimeout(() => void load(), 180);
});
watch(() => route.query.search, (value) => {
  const next = String(value || "");
  if (next !== search.value) search.value = next;
});

async function syncOfficial() {
  syncing.value = true;
  try {
    const response = await api.post("/schools/sync-official");
    message.success(`已同步 ${response.data.school_count} 所双一流高校及 0854 专业目录`);
    await load();
  } finally {
    syncing.value = false;
  }
}

async function exportCsv() {
  const response = await api.get("/schools", { params: { search: search.value, major_code: majorCode.value || undefined, page: 1, page_size: 100 } });
  const rows = response.data.items as SchoolDirectoryItem[];
  const escape = (value: unknown) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const csv = [
    ["学校", "地区", "层次", "0854专业", "最新年度", "复试线", "拟录取均分", "计划招生"].map(escape).join(","),
    ...rows.flatMap((school) => school.programs.length
      ? school.programs.map((program) => [school.name, `${school.province}${school.city}`, school.level, `${program.code} ${program.name}`, program.latest_year, program.score_line, program.admitted_avg_score, program.planned_enrollment].map(escape).join(","))
      : [[school.name, `${school.province}${school.city}`, school.level, "当前目录未检索到", "", "", "", ""].map(escape).join(",")]),
  ].join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `双一流院校0854目录-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function openProgram(school: SchoolDirectoryItem, program?: ProgramSummary): void {
  const id = program?.id || school.first_program_id;
  if (id) void router.push(`/schools/${school.id}/programs/${id}`);
}

function openCatalog(): void {
  if (window.yantu) void window.yantu.openExternal(catalog.value.source_url);
  else window.open(catalog.value.source_url, "_blank", "noopener,noreferrer");
}

onMounted(() => void load());
</script>

<template>
  <div class="page-stack schools-directory-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">第二轮“双一流”高校 · 0854 电子信息</p>
        <h1>院校数据库</h1>
        <p>公开专业目录与本地录取参考数据分层展示，支持按专业领域快速筛选。</p>
      </div>
      <div class="directory-heading-actions">
        <a-button :loading="syncing" @click="syncOfficial"><RefreshCw :size="15" />刷新目录</a-button>
        <a-button type="primary" @click="exportCsv"><Download :size="15" />导出当前结果</a-button>
      </div>
    </header>

    <section class="directory-controls" aria-label="院校筛选">
      <div class="directory-search"><Search :size="17" /><input v-model="search" placeholder="输入院校名称或城市" /></div>
      <div class="directory-summary"><strong>{{ total }}</strong><span>{{ majorCode ? "所院校开设当前专业" : "所双一流高校" }}</span></div>
      <button class="catalog-source" type="button" @click="openCatalog"><ExternalLink :size="14" /><span>{{ catalog.year }} 硕士专业目录</span></button>
    </section>

    <section class="major-directory-filter">
      <header><BookOpen :size="16" /><div><strong>专业领域</strong><span>选择后仅展示公开目录中的开设院校</span></div></header>
      <div>
        <button type="button" :class="{ active: !majorCode }" @click="majorCode = ''">全部院校</button>
        <button v-for="major in electronicInformationMajors" :key="major.code" type="button" :class="{ active: majorCode === major.code }" @click="majorCode = major.code">
          <span>{{ major.code }}</span>{{ major.shortLabel }}
        </button>
      </div>
    </section>

    <a-skeleton v-if="loading" active :paragraph="{ rows: 12 }" />
    <a-empty v-else-if="!items.length" description="当前条件没有匹配院校"><a-button @click="search = ''; majorCode = ''">清除筛选</a-button></a-empty>
    <section v-else class="school-directory-grid">
      <article v-for="item in items" :key="item.id" :class="['school-directory-card', { 'no-offering': !item.programs.length }]">
        <header>
          <div class="school-mark">
            <img v-if="schoolLogo(item.name) && !failedLogos.has(item.name)" :src="schoolLogo(item.name)" :alt="`${item.name}校徽`" width="46" height="46" loading="lazy" decoding="async" @error="failedLogos.add(item.name)" />
            <Building2 v-else :size="23" />
          </div>
          <div class="school-identity"><div><h2>{{ item.name }}</h2><span>{{ item.level }}</span></div><p><MapPin :size="13" />{{ item.province }} · {{ item.city }}</p></div>
          <button v-if="item.first_program_id" type="button" title="查看院校专业详情" aria-label="查看院校专业详情" @click="openProgram(item)"><ExternalLink :size="16" /></button>
        </header>
        <div class="school-discipline-tags"><span v-for="tag in item.tags.slice(1, 4)" :key="tag">{{ tag }}</span><span v-if="item.tags.length <= 1">建设学科由高校自主确定</span></div>
        <section v-if="item.programs.length" class="school-program-focus">
          <header><div><strong>{{ item.programs[0].code }} {{ item.programs[0].name }}</strong><span>{{ item.programs[0].degree_type }} · {{ item.programs[0].latest_year }} 参考数据</span></div><button type="button" @click="openProgram(item, item.programs[0])">录取趋势</button></header>
          <div><span>复试线<strong>{{ item.programs[0].score_line }}</strong></span><span>拟录取均分<strong>{{ item.programs[0].admitted_avg_score }}</strong></span><span>计划招生<strong>{{ item.programs[0].planned_enrollment }}</strong></span><span>学费/年<strong>¥{{ item.programs[0].tuition }}</strong></span></div>
        </section>
        <section v-else class="school-program-empty">
          <div class="empty-program-heading"><span><CircleSlash2 :size="18" /></span><div><strong>当前目录未检索到 0854 项目</strong><p>该院校仍保留在双一流高校总目录中</p></div></div>
          <div class="empty-program-facts"><span>0854 领域<strong>0</strong></span><span>目录年度<strong>{{ catalog.year }}</strong></span><span>院校层次<strong>{{ item.level }}</strong></span></div>
        </section>
        <footer>
          <div><template v-if="item.programs.length"><span v-for="program in item.programs.slice(0, 4)" :key="program.code">{{ program.code }}</span><small v-if="item.program_count > 4">+{{ item.program_count - 4 }}</small></template><template v-else><span>双一流高校</span><span>{{ item.province }}</span></template></div>
          <button v-if="item.first_program_id" type="button" @click="openProgram(item)"><TrendingUp :size="14" />查看招生项目</button>
          <span v-else class="catalog-empty-label">暂无 0854 招生项目</span>
        </footer>
      </article>
    </section>

    <a-pagination v-if="total > pageSize" v-model:current="page" :total="total" :page-size="pageSize" show-less-items @change="load" />
  </div>
</template>
