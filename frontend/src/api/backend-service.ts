import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, RectifyAuthView } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 整改授权回执：会议端签领派发 / 改签，整改督办授权查询 ──

export async function listMeetingReceipts(meetingId: number): Promise<EntryRow[]> {
  const response = await request(`/api/cross/meeting/${meetingId}/receipts`)
  if (!response.ok) throw new Error('回执列表读取失败')
  return await response.json()
}

export async function sendMeetingClaim(
  meetingId: number,
  payload: { unit: string; claimant: string; item: string; idemKey: string },
): Promise<ActionResult> {
  const query = new URLSearchParams({
    unit: payload.unit,
    claimant: payload.claimant,
    item: payload.item,
    idem_key: payload.idemKey,
  })
  const response = await request(`/api/cross/meeting/${meetingId}/claim?${query}`, {
    method: 'POST',
  })
  return await response.json()
}

export async function reassignMeetingClaim(
  meetingId: number,
  payload: { unit: string; operator: string },
): Promise<ActionResult> {
  const query = new URLSearchParams({ unit: payload.unit, operator: payload.operator })
  const response = await request(`/api/cross/meeting/${meetingId}/reassign?${query}`, {
    method: 'POST',
  })
  return await response.json()
}

export async function listRectifyAuthorizations(unit: string): Promise<RectifyAuthView[]> {
  const query = new URLSearchParams({ unit })
  const response = await request(`/api/cross/rectify/authorizations?${query}`)
  if (!response.ok) throw new Error('整改授权状态读取失败')
  return await response.json()
}
