/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 整改督办逐单授权状态：现场据此判断材料能否继续提交。 */
export type RectifyAuthView = {
  rectify_id: number
  整改事项: string
  决议事项: string
  回执编号: string
  回执状态: string
  当前授权单位: string
  本单位可继续提交: boolean
  提示: string
  材料归属: {
    整改单编号: string
    责任单位: string
    状态: string
    验收结果: string
    回执编号: string
  }[]
}
