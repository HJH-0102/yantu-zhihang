import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  Alert, Button, Checkbox, Collapse, ConfigProvider, Descriptions, Drawer, Empty,
  Form, Input, InputNumber, Modal, Pagination, Popconfirm, Progress, Radio, Rate,
  Result, Segmented, Select, Skeleton, Slider, Spin, Steps, Switch, Table, Timeline,
} from 'ant-design-vue'
import 'ant-design-vue/dist/reset.css'
import '@/assets/base.css'
import '@/assets/visual-refresh.css'
import App from './App.vue'
import { router } from './router'

const app = createApp(App).use(createPinia()).use(router)

for (const component of [
  Alert, Button, Checkbox, Collapse, ConfigProvider, Descriptions, Drawer, Empty,
  Form, Input, InputNumber, Modal, Pagination, Popconfirm, Progress, Radio, Rate,
  Result, Segmented, Select, Skeleton, Slider, Spin, Steps, Switch, Table, Timeline,
]) {
  app.use(component)
}

app.mount('#app')
