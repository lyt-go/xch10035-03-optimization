<template>
  <section class="page" data-testid="fertilizer-basis-page">
    <header class="page-head">
      <div>
        <h2>施肥依据与库存管理</h2>
        <p class="page-desc">
          调整方案前先按古树编号与采样日期筛选可用检测记录；有限肥料留料、退出/恢复资格与领用核销全程留痕，
          已生效调整固化当时检测结论，结论更正后仍可回查。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh-all" @click="reloadAll">刷新全部</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="basis-error">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="basis-notice" data-testid="basis-notice">{{ noticeMessage }}</p>

    <!-- 一、可用检测依据筛选 -->
    <h3 class="panel-title">① 调整方案前筛选可用检测记录</h3>
    <form class="filter-bar" @submit.prevent="loadBasis">
      <label class="filter-item">
        <span>古树编号</span>
        <input v-model="basisQuery.treeCode" data-testid="basis-tree-code" placeholder="如 TREE-0002" required />
      </label>
      <label class="filter-item">
        <span>采样日期（可选）</span>
        <input v-model="basisQuery.sampleDate" data-testid="basis-sample-date" placeholder="如 2026-08-15" />
      </label>
      <button class="btn primary" data-testid="basis-query" type="submit">筛选检测依据</button>
    </form>
    <div v-if="basisScope" class="table-scroll">
      <p class="basis-hint">
        古树 {{ basisScope.古树编号 }} 可用依据 {{ basisScope.可用数量 }} 条
        <template v-if="basisScope.采样日期">（采样日期 {{ basisScope.采样日期 }}）</template>
        ：仅同树、已公布且结论为「养分不足」的样本可用。
      </p>
      <table class="data-table" data-testid="basis-usable-table">
        <thead>
          <tr><th>检测编号</th><th>古树编号</th><th>采样日期</th><th>检测人</th><th>当前结论</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in basisScope.可用记录" :key="item.soil_test_id">
            <td>{{ item.检测编号 }}</td>
            <td>{{ item.古树编号 }}</td>
            <td>{{ item.检测日期 }}</td>
            <td>{{ item.检测人 }}</td>
            <td>{{ item.当前结论 }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="openAdjust(item.soil_test_id)">按此依据调整方案</button>
              <button class="link" type="button" @click="loadSoilUsage(item.soil_test_id)">查核销用量</button>
            </td>
          </tr>
          <tr v-if="!basisScope.可用记录.length">
            <td colspan="6" class="empty-state">当前没有可用检测依据，禁止据此调整或领用</td>
          </tr>
        </tbody>
      </table>
      <details class="excluded-box" data-testid="basis-excluded">
        <summary>不可用记录（{{ basisScope.排除记录.length }} 条，含排除原因）</summary>
        <table class="data-table">
          <thead>
            <tr><th>检测编号</th><th>古树编号</th><th>检测日期</th><th>当前结论</th><th>排除原因</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in basisScope.排除记录" :key="item.检测编号">
              <td>{{ item.检测编号 }}</td>
              <td>{{ item.古树编号 }}</td>
              <td>{{ item.检测日期 }}</td>
              <td>{{ item.当前结论 }}</td>
              <td>{{ item.排除原因 }}</td>
            </tr>
          </tbody>
        </table>
      </details>
    </div>

    <!-- 二、检测样本核销回查 -->
    <div v-if="soilUsage" class="usage-box" data-testid="soil-usage">
      <h3 class="panel-title">② 检测样本用量核销回查（{{ soilUsage.检测编号 }}）</h3>
      <p class="basis-hint">
        当前结论：{{ soilUsage.当前结论 }} ｜ 累计核销量：{{ soilUsage.累计核销量 }} 千克 ｜
        被引用 {{ soilUsage.引用记录.length }} 次
      </p>
      <table class="data-table">
        <thead>
          <tr><th>申领id</th><th>施肥编号</th><th>古树编号</th><th>预留用量</th><th>已核销量</th><th>资格状态</th><th>是否已核销</th></tr>
        </thead>
        <tbody>
          <tr v-for="ref in soilUsage.引用记录" :key="ref.申领id">
            <td>{{ ref.申领id }}</td>
            <td>{{ ref.施肥编号 }}</td>
            <td>{{ ref.古树编号 }}</td>
            <td>{{ ref.预留用量 }}</td>
            <td>{{ ref.已核销量 }}</td>
            <td>{{ ref.资格状态 }}</td>
            <td>{{ ref.是否已核销 ? '是' : '否' }}</td>
          </tr>
          <tr v-if="!soilUsage.引用记录.length">
            <td colspan="7" class="empty-state">该样本尚未被任何申领引用</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 三、库管库存视图 -->
    <h3 class="panel-title">③ 有限肥料库存与留料（库管视图）</h3>
    <div class="stat-row" data-testid="inventory-cards">
      <article v-for="batch in inventory" :key="batch.批次编号" class="stat-card">
        <span class="stat-label">{{ batch.批次编号 }}（{{ batch.肥料类型 }}）</span>
        <strong class="stat-value">可用 {{ batch.当前可用 }} {{ batch.计量单位 }}</strong>
        <p class="basis-hint">
          总量 {{ batch.库存总量 }} ｜ 已留料 {{ batch.已留料总量 }} ｜ 已核销出库 {{ batch.已核销出库 }}
        </p>
      </article>
    </div>
    <div class="table-scroll">
      <table class="data-table" data-testid="inventory-table">
        <thead>
          <tr>
            <th>申领id</th><th>施肥编号</th><th>古树编号</th><th>申请用量</th>
            <th>预留用量</th><th>已核销量</th><th>留料确认</th><th>资格状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="batch in inventory" :key="batch.批次编号">
            <tr v-for="row in batch.留料明细" :key="row.申领id" :data-testid="`application-row-${row.申领id}`">
              <td>{{ row.申领id }}</td>
              <td>{{ row.施肥编号 }}</td>
              <td>{{ row.古树编号 }}</td>
              <td>{{ row.申请用量 }}</td>
              <td>{{ row.预留用量 }}</td>
              <td>{{ row.已核销量 }}</td>
              <td>{{ row.留料确认 ? '库管已确认' : '待确认' }}</td>
              <td>{{ row.资格状态 }}</td>
              <td class="row-actions">
                <button v-if="!row.留料确认 && row.资格状态 !== '已退出'" class="link" type="button"
                  @click="run(confirmReservation(row.申领id))">确认留料</button>
                <button v-if="row.资格状态 !== '已核销' && row.资格状态 !== '已退出'" class="link" type="button"
                  @click="run(withdrawApplication(row.申领id))">退出候选</button>
                <button v-if="row.资格状态 === '已退出'" class="link" type="button"
                  @click="run(restoreApplication(row.申领id))">恢复资格</button>
                <button v-if="row.资格状态 !== '已核销' && row.资格状态 !== '已退出'" class="link" type="button"
                  @click="run(issueFertilizer(row.申领id))">领用核销</button>
              </td>
            </tr>
          </template>
          <tr v-if="!inventory.some((b) => b.留料明细.length)">
            <td colspan="9" class="empty-state">暂无申领记录</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 四、新申领与历史调整回查 -->
    <h3 class="panel-title">④ 发起申领 / 回查历史调整依据</h3>
    <form class="filter-bar" @submit.prevent="submitApply">
      <label class="filter-item">
        <span>施肥记录id</span>
        <input v-model.number="applyForm.planId" data-testid="apply-plan-id" type="number" min="1" required />
      </label>
      <label class="filter-item">
        <span>领用量（千克）</span>
        <input v-model.number="applyForm.quantity" data-testid="apply-quantity" type="number" min="0.1" step="0.1" required />
      </label>
      <button class="btn primary" data-testid="apply-submit" type="submit">发起申领</button>
    </form>
    <form class="filter-bar" @submit.prevent="loadAudit">
      <label class="filter-item">
        <span>施肥记录id（回查调整快照）</span>
        <input v-model.number="auditPlanId" data-testid="audit-plan-id" type="number" min="1" required />
      </label>
      <button class="btn" data-testid="audit-submit" type="submit">回查检测依据快照</button>
    </form>
    <div v-if="planAudit" class="table-scroll" data-testid="plan-audit">
      <p class="basis-hint">
        {{ planAudit.施肥编号 }}（{{ planAudit.古树编号 }}）历史调整 {{ planAudit.依据快照.length }} 次；
        即使样本后来退出候选列表，采用时结论仍原样保留。
      </p>
      <table class="data-table">
        <thead>
          <tr>
            <th>快照编号</th><th>检测编号</th><th>采样日期</th><th>采用时结论</th>
            <th>样本当前结论</th><th>结论是否已更正</th><th>是否仍在候选</th><th>生效时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="snap in planAudit.依据快照" :key="snap.快照编号">
            <td>{{ snap.快照编号 }}</td>
            <td>{{ snap.检测编号 }}</td>
            <td>{{ snap.采样日期 }}</td>
            <td><strong>{{ snap.采用时结论 }}</strong></td>
            <td>{{ snap.样本当前结论 }}</td>
            <td>{{ snap.结论是否已更正 ? '是（以快照为准）' : '否' }}</td>
            <td>{{ snap.是否仍在候选列表 ? '是' : '否（历史仍可回查）' }}</td>
            <td>{{ snap.生效时间 }}</td>
          </tr>
          <tr v-if="!planAudit.依据快照.length">
            <td colspan="8" class="empty-state">该施肥方案暂无已生效调整快照</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 调整方案弹窗：必须显式选定检测依据 -->
    <div v-if="adjustTarget" class="modal-backdrop" data-testid="adjust-modal">
      <form class="modal" @submit.prevent="submitAdjust">
        <h3>按检测依据调整施肥方案</h3>
        <p class="basis-hint">
          检测记录 id：{{ adjustTarget.soilTestId }}（{{ adjustTarget.检测编号 }}）。
          生效时将固化当时「养分不足」结论，之后样本更正不影响本次调整。
        </p>
        <label class="create-field">
          <span>施肥记录id</span>
          <input v-model.number="adjustTarget.planId" data-testid="adjust-plan-id" type="number" min="1" required />
        </label>
        <label class="create-field">
          <span>调整说明</span>
          <input v-model="adjustTarget.note" data-testid="adjust-note" placeholder="如：秋季追肥调整" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="adjustTarget = null">取消</button>
          <button class="btn primary" data-testid="adjust-submit" type="submit">确认调整并固化快照</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  adjustPlan,
  applyFertilizer,
  confirmReservation,
  fetchAvailableSoilTests,
  fetchInventory,
  fetchPlanAudit,
  fetchSoilUsage,
  issueFertilizer,
  restoreApplication,
  withdrawApplication,
  type BasisScope,
  type InventoryBatch,
  type PlanAudit,
  type SoilUsage,
} from '@/api/fertilizer-basis'

const errorMessage = ref('')
const noticeMessage = ref('')
const basisQuery = reactive({ treeCode: 'TREE-0002', sampleDate: '' })
const basisScope = ref<BasisScope | null>(null)
const inventory = ref<InventoryBatch[]>([])
const soilUsage = ref<SoilUsage | null>(null)
const planAudit = ref<PlanAudit | null>(null)
const auditPlanId = ref<number>(1)
const applyForm = reactive({ planId: 1, quantity: 8 })
const adjustTarget = ref<{ soilTestId: number; 检测编号: string; planId: number; note: string } | null>(null)

function fail(error: unknown) {
  errorMessage.value = error instanceof Error ? error.message : '操作失败'
  noticeMessage.value = ''
}

async function run<T>(promise: Promise<{ ok: boolean; message: string; data: T | null }>) {
  try {
    const result = await promise
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    noticeMessage.value = result.message
    errorMessage.value = ''
    await reloadAll()
  } catch (error) {
    fail(error)
  }
}

async function loadBasis() {
  try {
    basisScope.value = await fetchAvailableSoilTests(basisQuery.treeCode.trim(), basisQuery.sampleDate.trim())
  } catch (error) {
    fail(error)
  }
}

async function loadInventory() {
  inventory.value = await fetchInventory()
}

async function loadSoilUsage(soilTestId: number) {
  try {
    soilUsage.value = await fetchSoilUsage(soilTestId)
  } catch (error) {
    fail(error)
  }
}

async function loadAudit() {
  try {
    planAudit.value = await fetchPlanAudit(auditPlanId.value)
  } catch (error) {
    fail(error)
  }
}

async function submitApply() {
  await run(applyFertilizer(applyForm.planId, applyForm.quantity))
}

function openAdjust(soilTestId: number) {
  const item = basisScope.value?.可用记录.find((row) => row.soil_test_id === soilTestId)
  adjustTarget.value = {
    soilTestId,
    检测编号: item?.检测编号 ?? String(soilTestId),
    planId: 1,
    note: '',
  }
}

async function submitAdjust() {
  if (!adjustTarget.value) return
  const target = adjustTarget.value
  const result = await adjustPlan(target.planId, target.soilTestId, target.note)
  adjustTarget.value = null
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  noticeMessage.value = result.message
  errorMessage.value = ''
  await Promise.all([loadBasis(), loadAudit()])
}

async function reloadAll() {
  try {
    await Promise.all([loadInventory(), loadBasis()])
  } catch (error) {
    fail(error)
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.panel-title {
  margin: 24px 0 10px;
  font-size: 15px;
}
.basis-hint {
  font-size: 12px;
  color: var(--muted);
  margin: 6px 0;
}
.basis-notice {
  background: #ecfdf3;
  border: 1px solid #a6f4c5;
  color: #027a48;
  border-radius: 6px;
  padding: 8px 12px;
  font-size: 13px;
}
.excluded-box {
  margin-top: 10px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 12px;
}
.excluded-box summary {
  cursor: pointer;
  font-size: 13px;
  color: var(--muted);
}
.usage-box {
  margin-top: 16px;
}
</style>
