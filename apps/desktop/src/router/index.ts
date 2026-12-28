import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
const DashboardPage = () => import('@/pages/DashboardPage.vue')
const OnboardingPage = () => import('@/pages/OnboardingPage.vue')
const ProfilePage = () => import('@/pages/ProfilePage.vue')
const SettingsPage = () => import('@/pages/SettingsPage.vue')
const FeaturePage = () => import('@/pages/FeaturePage.vue')
const SchoolRecommendationPage = () => import('@/pages/SchoolRecommendationPage.vue')
const SchoolsPage = () => import('@/pages/SchoolsPage.vue')
const SchoolComparePage = () => import('@/pages/SchoolComparePage.vue')
const SchoolDetailPage = () => import('@/pages/SchoolDetailPage.vue')
const PlanPage = () => import('@/pages/PlanPage.vue')
const DataCenterPage = () => import('@/pages/DataCenterPage.vue')
const CoursesPage = () => import('@/pages/CoursesPage.vue')
const CourseWorkspacePage = () => import('@/pages/CourseWorkspacePage.vue')
const KnowledgeGraphPage = () => import('@/pages/KnowledgeGraphPage.vue')
const FormulaCardsPage = () => import('@/pages/FormulaCardsPage.vue')
const QuestionsPage = () => import('@/pages/QuestionsPage.vue')
const PracticePage = () => import('@/pages/PracticePage.vue')
const WrongBookPage = () => import('@/pages/WrongBookPage.vue')
const ExamsPage = () => import('@/pages/ExamsPage.vue')
const CodeLabPage = () => import('@/pages/CodeLabPage.vue')
const SimulatorsPage = () => import('@/pages/SimulatorsPage.vue')
const AssistantPage = () => import('@/pages/AssistantPage.vue')
const AgentTracePage = () => import('@/pages/AgentTracePage.vue')
const InterviewPage = () => import('@/pages/InterviewPage.vue')
const WatchlistPage = () => import('@/pages/WatchlistPage.vue')
const NotificationsPage = () => import('@/pages/NotificationsPage.vue')
const DiagnosticsPage = () => import('@/pages/DiagnosticsPage.vue')
const BrowserPage = () => import('@/pages/BrowserPage.vue')
const ResourceStudioPage = () => import('@/pages/ResourceStudioPage.vue')

const feature = (path: string, name: string, title: string, section: string): RouteRecordRaw => ({
  path, name, component: FeaturePage, meta: { title, section }, props: { title, section },
})

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/dashboard' },
  { path: '/onboarding', name: 'onboarding', component: OnboardingPage, meta: { title: '首次启动向导' } },
  { path: '/dashboard', name: 'dashboard', component: DashboardPage, meta: { title: '总览' } },
  { path: '/profile', name: 'profile', component: ProfilePage, meta: { title: '数字分身' } },
  { path: '/school-recommendation', name: 'school-recommendation', component: SchoolRecommendationPage, meta: { title: '智能择校' } },
  { path: '/schools', name: 'schools', component: SchoolsPage, meta: { title: '院校数据库' } },
  { path: '/schools/:schoolId/programs/:programId', name: 'school-program', component: SchoolDetailPage, meta: { title: '院校专业详情', parent: '/schools' } },
  { path: '/school-compare', name: 'school-compare', component: SchoolComparePage, meta: { title: '院校对比', parent: '/school-recommendation' } },
  { path: '/data-center', name: 'data-center', component: DataCenterPage, meta: { title: '资料中心' } },
  { path: '/plan', name: 'plan', component: PlanPage, meta: { title: '备考计划' } },
  { path: '/courses', name: 'courses', component: CoursesPage, meta: { title: '课程中心' } },
  { path: '/resource-studio', name: 'resource-studio', component: ResourceStudioPage, meta: { title: '个性化资源工坊' } },
  { path: '/courses/:courseId/workspace', name: 'course-workspace', component: CourseWorkspacePage, meta: { title: '课程学习工作台', parent: '/courses' } },
  { path: '/courses/:courseId/knowledge-graph', name: 'knowledge-graph', component: KnowledgeGraphPage, meta: { title: '知识图谱', parent: '/courses' } },
  { path: '/formula-cards', name: 'formula-cards', component: FormulaCardsPage, meta: { title: '公式与知识卡片', parent: '/courses' } },
  { path: '/questions', name: 'questions', component: QuestionsPage, meta: { title: '智能题库' } },
  { path: '/practice/:sessionId', name: 'practice', component: PracticePage, meta: { title: '练习模式', parent: '/questions' } },
  { path: '/exams', name: 'exams', component: ExamsPage, meta: { title: '模拟考试', parent: '/questions' } },
  { path: '/wrong-book', name: 'wrong-book', component: WrongBookPage, meta: { title: '错题医生' } },
  { path: '/code-lab', name: 'code-lab', component: CodeLabPage, meta: { title: '代码实验室' } },
  { path: '/simulators', name: 'simulators', component: SimulatorsPage, meta: { title: '408 模拟器', parent: '/courses' } },
  { path: '/assistant', name: 'assistant', component: AssistantPage, meta: { title: '研途助手', parent: '/dashboard' } },
  { path: '/interview', name: 'interview', component: InterviewPage, meta: { title: '复试模拟' } },
  { path: '/watchlist', name: 'watchlist', component: WatchlistPage, meta: { title: '院校信息更新' } },
  { path: '/notifications', name: 'notifications', component: NotificationsPage, meta: { title: '通知中心' } },
  { path: '/agent-trace', name: 'agent-trace', component: AgentTracePage, meta: { title: '处理记录' } },
  { path: '/settings', name: 'settings', component: SettingsPage, meta: { title: '设置' } },
  { path: '/diagnostics', name: 'diagnostics', component: DiagnosticsPage, meta: { title: '系统诊断', parent: '/settings' } },
  { path: '/browser/:resourceId', name: 'browser', component: BrowserPage, meta: { title: '来源浏览', parent: '/dashboard' } },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

export const router = createRouter({ history: createWebHashHistory(), routes })
const learningRoutes = new Set([
  'courses', 'course-workspace', 'knowledge-graph', 'formula-cards', 'data-center',
  'resource-studio', 'questions', 'practice', 'exams', 'wrong-book', 'code-lab', 'simulators',
])
router.afterEach((to) => {
  document.title = `${String(to.meta.title || '工作台')} · 研途智航`
  if (typeof to.name === 'string' && learningRoutes.has(to.name)) {
    localStorage.setItem('yantu.lastLearningRoute', to.fullPath)
  }
})
