<template>
  <section class="auth-panel" data-testid="meeting-auth-panel">
    <h3 class="panel-title">决议承办签领</h3>
    <p class="panel-desc">
      从会议端为已确认的决议事项发送签领请求，生成整改授权回执；承办归属有变时由会议负责人改签。
      断网时签领请求会暂存离线队列，恢复后同一签领只产生一份授权。
    </p>

    <div class="panel-bar">
      <label class="panel-field">
        <span>决议事项（会议）</span>
        <select v-model.number="selectedId" data-testid="auth-meeting-select" @change="loadReceipts">
          <option v-for="row in rows" :key="row.id" :value="row.id">
            {{ row.登记编号 }}｜{{ row.决议事项 }}（{{ row.status }}）
          </option>
        </select>
      </label>
      <span v-if="!online" class="offline-badge">离线模式</span>
    </div>

    <div v-if="selectedMeeting" class="panel-grid">
      <form class="panel-form" @submit.prevent="submitClaim">
        <h4>发送签领请求</h4>
        <label class="panel-field">
          <span>承办单位</span>
          <input v-model="claimForm.unit" data-testid="claim-unit" required placeholder="接手整改的责任单位" />
        </label>
        <label class="panel-field">
          <span>签领人</span>
          <input v-model="claimForm.claimant" data-testid="claim-claimant" placeholder="现场签领人" />
        </label>
        <label class="panel-field">
          <span>整改事项</span>
          <input v-model="claimForm.item" data-testid="claim-item" :placeholder="String(selectedMeeting.决议事项 ?? '')" />
        </label>
        <button class="btn primary" data-testid="claim-submit" type="submit" :disabled="busy">
          {{ online ? '发送签领请求' : '暂存离线队列' }}
        </button>
      </form>

      <form class="panel-form" @submit.prevent="submitReassign">
        <h4>改签承办单位</h4>
        <label class="panel-field">
          <span>新承办单位</span>
          <input v-model="reassignForm.unit" data-testid="reassign-unit" required placeholder="改签给另一单位" />
        </label>
        <label class="panel-field">
          <span>改签人</span>
          <input v-model="reassignForm.operator" data-testid="reassign-operator" placeholder="会议负责人" />
        </label>
        <button class="btn" data-testid="reassign-submit" type="submit" :disabled="busy || !online">
          改签生效
        </button>
        <p v-if="!online" class="panel-hint">离线时不能改签，恢复网络后操作。</p>
      </form>
    </div>

    <div v-if="receipts.length" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>回执编号</th><th>承办单位</th><th>签领人</th><th>确认人</th><th>状态</th><th>协办记录</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="receipt in receipts" :key="receipt.id" :data-testid="`receipt-${receipt.id}`">
            <td>{{ receipt.登记编号 }}</td>
            <td>{{ receipt.承办单位 }}</td>
            <td>{{ receipt.签领人 || '—' }}</td>
            <td>{{ receipt.确认人 || '—' }}</td>
            <td>{{ receipt.status }}</td>
            <td>{{ receipt.协办记录 || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="panel-hint">该决议事项尚未派发签领，责任单位到现场后在此确认承办归属。</p>

    <p v-if="message" class="panel-message" data-testid="auth-message">{{ message }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  listMeetingReceipts,
  reassignMeetingClaim,
  sendMeetingClaim,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { enqueueOffline, isOnline } from '@/utils/offline-queue'

const props = defineProps<{ rows: EntryRow[] }>()

const selectedId = ref<number>(0)
const receipts = ref<EntryRow[]>([])
const claimForm = ref({ unit: '', claimant: '', item: '' })
const reassignForm = ref({ unit: '', operator: '' })
const message = ref('')
const busy = ref(false)
const online = ref(isOnline())
// 签领标识在请求成功前保持不变：断网重发同一签领只产生一份授权
const idemKey = ref(newIdemKey())

const selectedMeeting = computed(() =>
  props.rows.find((row) => row.id === selectedId.value),
)

function newIdemKey(): string {
  return typeof crypto !== 'undefined' && crypto.randomUUID
    ? crypto.randomUUID()
    : `claim_${Date.now()}_${Math.random().toString(36).slice(2)}`
}

async function loadReceipts() {
  if (!selectedId.value) return
  try {
    receipts.value = await listMeetingReceipts(selectedId.value)
  } catch {
    receipts.value = []
  }
}

async function submitClaim() {
  if (!selectedMeeting.value || busy.value) return
  busy.value = true
  message.value = ''
  const unit = claimForm.value.unit.trim()
  try {
    if (!online.value) {
      enqueueOffline({
        module: 'rectify_auth_claim',
        values: {
          _meeting_id: String(selectedMeeting.value.id),
          _idem_key: idemKey.value,
          承办单位: unit,
          签领人: claimForm.value.claimant.trim(),
          整改事项: claimForm.value.item.trim() || String(selectedMeeting.value.决议事项 ?? ''),
        },
      })
      idemKey.value = newIdemKey()
      message.value = '已暂存至离线队列，恢复网络后自动同步；同一签领只会产生一份授权'
      return
    }
    const result = await sendMeetingClaim(selectedMeeting.value.id, {
      unit,
      claimant: claimForm.value.claimant.trim(),
      item: claimForm.value.item.trim(),
      idemKey: idemKey.value,
    })
    message.value = result.message
    if (result.ok) {
      idemKey.value = newIdemKey()
      claimForm.value = { unit: '', claimant: '', item: '' }
      await loadReceipts()
    }
  } catch (error) {
    message.value = error instanceof Error ? error.message : '签领请求发送失败'
  } finally {
    busy.value = false
  }
}

async function submitReassign() {
  if (!selectedMeeting.value || busy.value) return
  busy.value = true
  message.value = ''
  try {
    const result = await reassignMeetingClaim(selectedMeeting.value.id, {
      unit: reassignForm.value.unit.trim(),
      operator: reassignForm.value.operator.trim(),
    })
    message.value = result.message
    if (result.ok) {
      reassignForm.value.unit = ''
      await loadReceipts()
    }
  } catch (error) {
    message.value = error instanceof Error ? error.message : '改签失败'
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  const confirmed = props.rows.find((row) => row.status === '已确认')
  selectedId.value = Number((confirmed ?? props.rows[0])?.id ?? 0)
  void loadReceipts()
})
</script>

<style scoped>
.auth-panel {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
}
.panel-title { margin: 0 0 6px; font-size: 16px; }
.panel-desc { margin: 0 0 12px; color: var(--muted); font-size: 12px; }
.panel-bar { display: flex; gap: 12px; align-items: flex-end; margin-bottom: 12px; flex-wrap: wrap; }
.panel-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-bottom: 12px; }
.panel-form { border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.panel-form h4 { margin: 0 0 10px; font-size: 14px; }
.panel-field { display: block; margin-bottom: 10px; }
.panel-field span { display: block; color: var(--muted); font-size: 12px; margin-bottom: 4px; }
.panel-field input, .panel-field select {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
}
.panel-hint { color: var(--muted); font-size: 12px; }
.panel-message { margin: 10px 0 0; font-size: 13px; color: var(--brand); }
</style>
