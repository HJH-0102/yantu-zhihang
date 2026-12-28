<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { BookOpen, Network, Plus, Upload } from "lucide-vue-next";
import { api } from "@/services/api";
interface Course {
  id: number;
  name: string;
  category: string;
  color: string;
  chapter_count: number;
  unit_count: number;
  lesson_count: number;
  knowledge_point_count: number;
  curriculum_point_count: number;
  question_count: number;
  mastery: number;
  document_count: number;
}
const router = useRouter();
const courses = ref<Course[]>([]);
const loading = ref(true);
const createOpen = ref(false);
const name = ref("");
async function load() {
  loading.value = true;
  try {
    courses.value = (await api.get<Course[]>("/courses")).data;
  } finally {
    loading.value = false;
  }
}
async function create() {
  if (!name.value) return;
  await api.post("/courses", { name: name.value });
  createOpen.value = false;
  name.value = "";
  await load();
}
onMounted(() => void load());
</script>
<template>
  <div class="page-stack" data-testid="page-courses">
    <header class="page-heading">
      <div>
        <p class="eyebrow">408 课程包</p>
        <h1>课程中心</h1>
        <p>课程与资料、知识图谱、题库、计划和代码实验共享同一数据模型。</p>
      </div>
      <a-button type="primary" @click="createOpen = true"
        ><Plus :size="15" />创建课程</a-button
      >
    </header>
    <a-skeleton v-if="loading" active /><a-empty
      v-else-if="!courses.length"
      description="还没有课程"
      ><a-button type="primary" @click="createOpen = true"
        >创建第一门课程</a-button
      ></a-empty
    >
    <section v-else class="course-grid">
      <article
        v-for="course in courses"
        :key="course.id"
        :style="{ '--course-color': course.color }"
      >
        <header>
          <span>{{ course.category }}</span
          ><strong>{{ course.name }}</strong>
        </header>
        <div class="course-mastery">
          <div><i :style="{ width: `${course.mastery}%` }" /></div>
          <strong>{{ course.mastery }}%</strong>
        </div>
        <dl>
          <div>
            <dt>{{ course.lesson_count ?? course.chapter_count }}</dt>
            <dd>课时</dd>
          </div>
          <div>
            <dt>{{ course.question_count ?? 0 }}</dt>
            <dd>已验证题目</dd>
          </div>
          <div>
            <dt>{{ course.document_count }}</dt>
            <dd>资料</dd>
          </div>
        </dl>
        <footer>
          <a-button
            type="primary"
            size="small"
            @click="router.push({ path: `/courses/${course.id}/workspace`, query: { tab: 'lecture' } })"
            ><BookOpen :size="14" />进入学习</a-button
          ><a-button
            size="small"
            @click="router.push(`/courses/${course.id}/knowledge-graph`)"
            ><Network :size="14" />知识图谱</a-button
          ><a-button size="small" href="#/data-center"
            ><Upload :size="14"
          /></a-button>
        </footer>
      </article>
    </section>
    <a-modal
      v-model:open="createOpen"
      title="创建课程"
      ok-text="创建"
      @ok="create"
      ><a-form layout="vertical"
        ><a-form-item label="课程名称" required
          ><a-input
            v-model:value="name"
            placeholder="例如：数据库系统" /></a-form-item
        ><a-alert
          type="info"
          show-icon
          message="创建后可导入资料并由课程 Agent 提取知识点。" /></a-form
    ></a-modal>
  </div>
</template>
