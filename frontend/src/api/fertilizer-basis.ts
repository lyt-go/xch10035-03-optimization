/** 施肥方案-检测依据与肥料库存专用接口封装。 */
import { fetchJson, request } from './client'

const BASE = '/api/fertilizer-basis'

export type BasisRecord = {
  soil_test_id: number
  检测编号: string
  古树编号: string
  检测日期: string
  检测人: string
  当前结论: string
  结论轨迹: Array<Record<string, string | number | null>>
}

export type ExcludedRecord = {
  检测编号: string
  古树编号: string
  检测日期: string
  当前结论: string
  排除原因: string
}

export type BasisScope = {
  古树编号: string
  采样日期: string | null
  可用记录: BasisRecord[]
  排除记录: ExcludedRecord[]
  可用数量: number
}

export type BasisResult<T> = { ok: boolean; message: string; data: T | null }

export type Application = {
  id: number
  施肥记录id: number
  施肥编号: string
  古树编号: string
  批次编号: string
  申请用量: number
  预留用量: number
  已核销量: number
  留料确认: boolean
  资格状态: string
  soil_test_id: number | null
  创建时间: string
  更新时间: string
}

export type InventoryBatch = {
  批次编号: string
  肥料类型: string
  计量单位: string
  库存总量: number
  已留料总量: number
  已核销出库: number
  当前可用: number
  留料明细: Array<{
    申领id: number
    施肥编号: string
    古树编号: string
    申请用量: number
    预留用量: number
    已核销量: number
    留料确认: boolean
    资格状态: string
  }>
}

export type BasisSnapshot = {
  快照编号: string
  soil_test_id: number
  检测编号: string
  古树编号: string
  采样日期: string
  采用时结论: string
  调整说明: string
  生效时间: string
  样本当前结论: string
  是否仍在候选列表: boolean
  结论是否已更正: boolean
}

export type PlanAudit = {
  存在: boolean
  施肥编号?: string
  古树编号?: string
  依据快照: BasisSnapshot[]
  当前可用依据: BasisRecord[]
}

export type SoilUsage = {
  存在: boolean
  检测编号?: string
  古树编号?: string
  当前结论?: string
  累计核销量: number
  引用记录: Array<{
    申领id: number
    施肥编号: string
    古树编号: string
    预留用量: number
    已核销量: number
    是否已核销: boolean
    资格状态: string
  }>
}

async function postAction<T>(path: string, body: Record<string, unknown> = {}): Promise<BasisResult<T>> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`接口返回 ${response.status}，操作未生效`)
  return (await response.json()) as BasisResult<T>
}

/** 调整方案前筛选可用检测记录：同树、已公布、养分不足。 */
export function fetchAvailableSoilTests(treeCode: string, sampleDate = ''): Promise<BasisScope> {
  const query = new URLSearchParams({ tree_code: treeCode })
  if (sampleDate) query.set('sample_date', sampleDate)
  return fetchJson<BasisScope>(`${BASE}/soil-tests?${query.toString()}`)
}

/** 生效施肥调整并固化当时检测结论快照。 */
export function adjustPlan(
  planId: number,
  soilTestId: number,
  adjustNote: string,
): Promise<BasisResult<unknown>> {
  return postAction(`${BASE}/plans/${planId}/adjust`, {
    soil_test_id: soilTestId,
    adjust_note: adjustNote,
  })
}

/** 回查施肥方案历次调整采用的检测结论。 */
export function fetchPlanAudit(planId: number): Promise<PlanAudit> {
  return fetchJson<PlanAudit>(`${BASE}/plans/${planId}/audit`)
}

/** 施肥员填写领用量发起申领。 */
export function applyFertilizer(
  planId: number,
  requestQuantity: number,
): Promise<BasisResult<Application>> {
  return postAction<Application>(`${BASE}/applications`, {
    plan_id: planId,
    request_quantity: requestQuantity,
  })
}

export function confirmReservation(id: number): Promise<BasisResult<Application>> {
  return postAction<Application>(`${BASE}/applications/${id}/confirm`)
}

export function withdrawApplication(id: number): Promise<BasisResult<Application>> {
  return postAction<Application>(`${BASE}/applications/${id}/withdraw`)
}

export function restoreApplication(id: number): Promise<BasisResult<Application>> {
  return postAction<Application>(`${BASE}/applications/${id}/restore`)
}

export function issueFertilizer(
  id: number,
  quantity?: number,
): Promise<BasisResult<Application>> {
  return postAction<Application>(`${BASE}/applications/${id}/issue`, {
    ...(quantity ? { quantity } : {}),
  })
}

export function fetchApplication(id: number): Promise<Application> {
  return fetchJson<Application>(`${BASE}/applications/${id}`)
}

/** 库管视图：批次总量、为各申请保留量、已核销与当前可用。 */
export function fetchInventory(): Promise<InventoryBatch[]> {
  return fetchJson<InventoryBatch[]>(`${BASE}/inventory`)
}

/** 土壤检测侧回查样本被引用的预留与核销用量。 */
export function fetchSoilUsage(soilTestId: number): Promise<SoilUsage> {
  return fetchJson<SoilUsage>(`${BASE}/soil-tests/${soilTestId}/usage`)
}
