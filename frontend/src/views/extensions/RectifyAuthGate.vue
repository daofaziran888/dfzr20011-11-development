<template>
  <section class="auth-gate" data-testid="rectify-auth-gate">
    <h3 class="panel-title">整改授权状态</h3>
    <p class="panel-desc">
      会议派发的验收申请按整改授权回执办理：同一决议事项同时仅有一个单位可据授权提交与验收。
      填写本单位名称后，切回页面会自动刷新，确认自己的材料能否继续提交。
    </p>

    <div class="panel-bar">
      <label class="panel-field">
        <span>本单位名称</span>
        <input
          v-model="unit"
          data-testid="gate-unit"
          placeholder="例如：市生态环境局"
          @change="persistAndReload"
        />
      </label>
      <button class="btn" data-testid="gate-refresh" type="button" @click="load">刷新授权状态</button>
      <span v-if="loading" class="panel-hint">正在核对授权回执…</span>
    </div>

    <p v-if="!unit" class="panel-hint">请先填写本单位名称，才能判断材料能否继续提交。</p>

    <div v-if="unit" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>整改事项</th><th>当前授权单位</th><th>授权回执</th><th>材料能否继续提交</th><th>材料归属</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="view in visibleViews" :key="view.rectify_id" :data-testid="`gate-${view.rectify_id}`">
            <td>{{ view.整改事项 }}</td>
            <td>{{ view.当前授权单位 || '—' }}</td>
            <td>
              <span v-if="view.回执编号">{{ view.回执编号 }}（{{ view.回执状态 }}）</span>
              <span v-else>—</span>
            </td>
            <td>
              <span
                class="gate-badge"
                :class="view.本单位可继续提交 ? 'can' : 'blocked'"
                :data-testid="`gate-badge-${view.rectify_id}`"
              >
                {{ view.本单位可继续提交 ? '可继续提交' : '仅供回看' }}
              </span>
              <span class="gate-tip">{{ view.提示 }}</span>
            </td>
            <td>
              <span
                v-for="material in view.材料归属"
                :key="material.整改单编号"
                class="material-chip"
                :title="`${material.状态}｜${material.验收结果}｜${material.回执编号}`"
              >
                {{ material.责任单位 }}·{{ material.整改单编号 }}
              </span>
              <span v-if="!view.材料归属.length">—</span>
            </td>
          </tr>
          <tr v-if="!visibleViews.length">
            <td colspan="5" class="empty-state">当前列表没有需要核对授权的整改单</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import { listRectifyAuthorizations } from '@/api/backend-service'
import type { EntryRow, RectifyAuthView } from '@/data/types'

const props = defineProps<{ rows: EntryRow[] }>()

const UNIT_KEY = 'rectify_auth_unit'
const unit = ref(localStorage.getItem(UNIT_KEY) ?? '')
const views = ref<RectifyAuthView[]>([])
const loading = ref(false)
const errorMessage = ref('')

const visibleViews = computed(() => {
  const ids = new Set(props.rows.map((row) => Number(row.id)))
  return views.value.filter((view) => ids.has(view.rectify_id))
})

function persistAndReload() {
  localStorage.setItem(UNIT_KEY, unit.value.trim())
  void load()
}

async function load() {
  if (!unit.value.trim()) return
  loading.value = true
  errorMessage.value = ''
  try {
    views.value = await listRectifyAuthorizations(unit.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '授权状态读取失败'
  } finally {
    loading.value = false
  }
}

// 现场切回页面时重新核对授权，确认材料能否继续提交
function onVisible() {
  if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
    void load()
  }
}

watch(
  () => props.rows.map((row) => row.id).join(','),
  () => void load(),
)

onMounted(() => {
  void load()
  document.addEventListener('visibilitychange', onVisible)
  window.addEventListener('focus', onVisible)
})

onUnmounted(() => {
  document.removeEventListener('visibilitychange', onVisible)
  window.removeEventListener('focus', onVisible)
})
</script>

<style scoped>
.auth-gate {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
}
.panel-title { margin: 0 0 6px; font-size: 16px; }
.panel-desc { margin: 0 0 12px; color: var(--muted); font-size: 12px; }
.panel-bar { display: flex; gap: 12px; align-items: flex-end; margin-bottom: 12px; flex-wrap: wrap; }
.panel-field { display: block; }
.panel-field span { display: block; color: var(--muted); font-size: 12px; margin-bottom: 4px; }
.panel-field input {
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
  min-width: 220px;
}
.panel-hint { color: var(--muted); font-size: 12px; }
.gate-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 600;
  margin-right: 6px;
}
.gate-badge.can { background: #dcfce7; color: #166534; }
.gate-badge.blocked { background: #fee2e2; color: #991b1b; }
.gate-tip { display: block; color: var(--muted); font-size: 12px; margin-top: 4px; }
.material-chip {
  display: inline-block;
  background: #eef2f6;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 2px 8px;
  font-size: 12px;
  margin: 2px 4px 2px 0;
  white-space: nowrap;
}
</style>
