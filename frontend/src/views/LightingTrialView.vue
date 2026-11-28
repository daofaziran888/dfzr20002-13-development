<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>灯光试灯交接</h2>
        <p class="page-desc">
          按展位登记灯位、色温和控制通道，生成与用电回路关联的试灯交接单，供用电配置分配资源。
          同号通道按展位区分，同一展位同一通道同一时刻只能发给一场试灯。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-board" type="button" @click="reload">刷新交接视图</button>
        <button class="btn primary" data-testid="open-trial-create" type="button" @click="openCreate">
          登记试灯交接单
        </button>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>展位编号</span>
        <input v-model="boothNo" data-testid="trial-booth-filter" placeholder="如 BOOT-A01，留空看全部" />
      </label>
      <button class="btn primary" data-testid="trial-query" type="submit">查询</button>
      <button class="btn ghost" type="button" @click="resetFilter">显示全部展位</button>
    </form>

    <p v-if="errorMessage" class="error-text" data-testid="trial-error">{{ errorMessage }}</p>
    <p v-if="actionMessage" class="success-text" data-testid="trial-message">{{ actionMessage }}</p>

    <div v-if="board" class="stat-row">
      <article v-for="card in summaryCards" :key="card.label" class="stat-card">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </div>

    <template v-if="board">
      <!-- 冲突提示 -->
      <section v-if="conflicts.length" class="conflict-banner" data-testid="trial-conflicts">
        <h4>通道冲突（{{ conflicts.length }}）</h4>
        <article v-for="item in conflicts" :key="item.id" class="conflict-item">
          <strong>{{ item.展位编号 }} · {{ item.控制通道 }}</strong>
          <span>{{ item.冲突原因 || '同展位同通道已被其他班次占用' }}</span>
          <span class="conflict-release">
            可领用时刻：{{ item.可领用时刻 || '待占用试灯交回后确定' }}
          </span>
        </article>
      </section>

      <!-- 两班各自的试灯回执 -->
      <section class="board-card" data-testid="trial-shifts">
        <h4>按班次核对试灯回执</h4>
        <div class="shift-grid">
          <article v-for="shift in board.shifts" :key="shift.班次" class="shift-card">
            <header class="shift-head">
              <strong>{{ shift.班次 }}</strong>
              <span class="muted">{{ shift.试灯班组 }}</span>
            </header>

            <h5>试灯回执（{{ shift.回执.length }}）</h5>
            <table v-if="shift.回执.length" class="mini-table">
              <thead>
                <tr><th>回执</th><th>通道</th><th>开试色温</th><th>实测</th><th>交回</th></tr>
              </thead>
              <tbody>
                <tr v-for="receipt in shift.回执" :key="receipt.id">
                  <td>{{ receipt.回执编号 }}</td>
                  <td>{{ receipt.控制通道 }}</td>
                  <td>{{ receipt.开试色温 }}</td>
                  <td>{{ receipt.实测色温 }}</td>
                  <td>{{ receipt.交回时刻 || '—' }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="empty-state">尚无已交回的回执</p>

            <h5>还能做的试灯（{{ shift.待试.length }}）</h5>
            <ul v-if="shift.待试.length" class="pending-list">
              <li v-for="item in shift.待试" :key="item.id" :class="`pending-${item.状态}`">
                <span class="pending-channel">{{ item.控制通道 }}</span>
                <span>设定 {{ item.设定色温 }}（{{ item.方案版本 || '—' }}）</span>
                <span class="pending-state">{{ item.状态 }}</span>
                <span class="pending-hint">{{ item.还能做的试灯 }}</span>
                <span v-if="item.可领用时刻" class="pending-release">
                  通道 {{ item.可领用时刻 }} 可领
                </span>
              </li>
            </ul>
            <p v-else class="empty-state">没有待试申请</p>
          </article>
        </div>
      </section>

      <!-- 通道资源 -->
      <section class="board-card" data-testid="trial-channels">
        <h4>控制通道与用电回路</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>展位</th><th>控制通道</th><th>关联回路</th><th>通道状态</th>
              <th>当前占用</th><th>等待申请</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="channel in board.channels" :key="`${channel.展位编号}-${channel.控制通道}`">
              <td>{{ channel.展位编号 }}</td>
              <td>{{ channel.控制通道 }}</td>
              <td>{{ channel.关联回路 || '—' }}</td>
              <td>
                <span :class="channel.状态 === '占用中' ? 'tag-warn' : 'tag-ok'">{{ channel.状态 }}</span>
              </td>
              <td>
                <span v-if="channel.占用">
                  {{ channel.占用.班次 }} · 开试 {{ channel.占用.开试色温 || channel.占用.设定色温 }}
                  · 占用至 {{ channel.占用.占用至 || '待定' }}
                </span>
                <span v-else>—</span>
              </td>
              <td>
                <span v-for="waiter in channel.等待申请" :key="waiter.试灯交接单" class="waiter-tag">
                  {{ waiter.班次 }}（{{ waiter.设定色温 }}）{{ waiter.可领用时刻 }} 可领
                </span>
                <span v-if="!channel.等待申请.length">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- 试灯交接单明细 -->
      <section class="board-card" data-testid="trial-items">
        <h4>试灯交接单</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>展位</th><th>灯位</th><th>控制通道</th><th>设定色温</th><th>开试色温</th>
              <th>实测色温</th><th>关联回路</th><th>班次</th><th>状态</th>
              <th>可领用时刻</th><th>回执</th><th>动作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in board.items"
              :key="row.id"
              :data-testid="`trial-row-${row.id}`"
              :data-status="row.状态"
            >
              <td>{{ row.展位编号 }}</td>
              <td>{{ row.灯位坐标 }}</td>
              <td>{{ row.控制通道 }}</td>
              <td>{{ row.设定色温 }}</td>
              <td>{{ row.开试色温 || '—' }}</td>
              <td>{{ row.实测色温 || '—' }}</td>
              <td>{{ row.关联回路 || '—' }}</td>
              <td>{{ row.班次 }}</td>
              <td>
                <span :class="statusClass(row.状态)">{{ row.状态 }}</span>
              </td>
              <td>{{ row.可领用时刻 || '—' }}</td>
              <td>
                <span v-if="row.回执编号">
                  {{ row.回执编号 }}
                  <span v-if="row.回执完整" class="tag-ok">完整</span>
                  <span v-else class="tag-warn">缺实测</span>
                </span>
                <span v-else>—</span>
              </td>
              <td class="row-actions">
                <button
                  v-for="action in row.可执行动作"
                  :key="action"
                  class="link"
                  type="button"
                  :data-testid="`trial-action-${row.id}-${action}`"
                  @click="runAction(action, row)"
                >
                  {{ action }}
                </button>
              </td>
            </tr>
            <tr v-if="!board.items.length">
              <td colspan="12" class="empty-state">没有符合条件的试灯交接单</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>

    <!-- 登记试灯交接单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="trial-create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记试灯交接单</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="createValues[field]"
            :data-testid="`trial-create-${field}`"
            :required="requiredFields.includes(field)"
            :placeholder="placeholderFor(field)"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="trial-submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 交回实测 -->
    <div v-if="returning" class="modal-backdrop" data-testid="trial-return-modal">
      <form class="modal" @submit.prevent="submitReturn">
        <h3>交回实测</h3>
        <p class="muted">
          {{ returning.展位编号 }} · {{ returning.控制通道 }} · {{ returning.班次 }}
          · 开试设定 {{ returning.开试色温 || returning.设定色温 }}
        </p>
        <label class="create-field">
          <span>实测色温</span>
          <input
            v-model="measuredKelvin"
            data-testid="trial-measured"
            placeholder="如 3280K"
            required
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="returning = null">取消</button>
          <button class="btn primary" data-testid="trial-submit-return" type="submit">确认回执</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { createEntry } from '@/api/backend-service'
import {
  acquireChannel,
  fetchTrialBoard,
  returnTrial,
  startTrial,
  withdrawTrial,
} from '@/api/lighting-trial'
import type { TrialActionResult, TrialBoard, TrialSlip } from '@/data/lighting-trial-types'

const board = ref<TrialBoard | null>(null)
const boothNo = ref('')
const errorMessage = ref('')
const actionMessage = ref('')

const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const returning = ref<TrialSlip | null>(null)
const measuredKelvin = ref('')

const createFields = ['展位编号', '灯位坐标', '控制通道', '设定色温', '方案版本', '方案来源', '关联回路', '试灯班组', '班次', '预计交回时刻', '备注说明']
const requiredFields = ['展位编号', '灯位坐标', '控制通道', '设定色温', '试灯班组', '班次']

const summaryCards = computed(() => {
  const summary = board.value?.summary ?? {}
  return [
    { label: '试灯交接单', value: summary['试灯交接单总数'] ?? 0 },
    { label: '试灯中', value: summary['试灯中'] ?? 0 },
    { label: '冲突挂起', value: summary['冲突挂起'] ?? 0 },
    { label: '已完成回执', value: summary['已完成回执'] ?? 0 },
  ]
})

const conflicts = computed(() => (board.value?.items ?? []).filter((item) => item.状态 === '冲突挂起'))

function placeholderFor(field: string): string {
  const hints: Record<string, string> = {
    展位编号: 'BOOT-A01',
    灯位坐标: 'A区(6,5,8)',
    控制通道: 'CH05-CH08',
    设定色温: '3200K',
    方案版本: 'v1.0',
    方案来源: 'LIGH-0002',
    关联回路: '留空自动取展位已确认回路',
    试灯班组: '灯光一班',
    班次: '第一班',
    预计交回时刻: '2026-09-15 12:00',
  }
  return hints[field] ?? ''
}

function statusClass(status: string): string {
  if (status === '已交回') return 'tag-ok'
  if (status === '冲突挂起') return 'tag-danger'
  if (status === '试灯中') return 'tag-warn'
  return 'tag-plain'
}

function resetFilter() {
  boothNo.value = ''
  void reload()
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const values = Object.fromEntries(
      Object.entries(createValues.value).filter(([, value]) => String(value).trim() !== ''),
    )
    const result = await createEntry('lighting_trial', values)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    actionMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: TrialSlip) {
  errorMessage.value = ''
  actionMessage.value = ''
  if (action === '交回实测') {
    returning.value = row
    measuredKelvin.value = ''
    return
  }
  try {
    let result: TrialActionResult
    if (action === '领用通道') result = await acquireChannel(row.id)
    else if (action === '开试') result = await startTrial(row.id)
    else if (action === '撤回申请') result = await withdrawTrial(row.id)
    else throw new Error(`未知动作：${action}`)
    if (!result.ok) throw new Error(result.message)
    actionMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
    await reload()
  }
}

async function submitReturn() {
  if (!returning.value) return
  errorMessage.value = ''
  try {
    const result = await returnTrial(returning.value.id, measuredKelvin.value.trim())
    if (!result.ok) throw new Error(result.message)
    actionMessage.value = result.message
    returning.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交回实测失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    board.value = await fetchTrialBoard(boothNo.value.trim() || undefined)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '试灯交接视图读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.stat-row { display: flex; gap: 12px; margin-bottom: 12px; }
.board-card {
  background: #f8f9fa; border-radius: 8px; padding: 16px; margin-bottom: 16px;
}
.board-card h4 { margin: 0 0 12px; color: #333; }
.board-card h5 { margin: 12px 0 6px; font-size: 13px; color: #555; }
.muted { color: #94a3b8; font-size: 12px; }
.success-text { color: #15803d; }
.conflict-banner {
  background: #fff1f0; border: 1px solid #ffccc7; border-radius: 8px;
  padding: 12px 16px; margin-bottom: 16px;
}
.conflict-banner h4 { margin: 0 0 8px; color: #b42318; }
.conflict-item {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: baseline;
  font-size: 13px; padding: 6px 0; border-top: 1px dashed #ffccc7;
}
.conflict-item:first-of-type { border-top: none; }
.conflict-release { color: #b42318; font-weight: 600; }
.shift-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.shift-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.shift-head { display: flex; gap: 8px; align-items: baseline; }
.mini-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.mini-table th, .mini-table td { border: 1px solid var(--border); padding: 4px 6px; text-align: left; }
.pending-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.pending-list li {
  display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline;
  padding: 6px 8px; border-radius: 6px; background: #f8f9fa; font-size: 12px;
}
.pending-list li.pending-冲突挂起 { background: #fff1f0; }
.pending-list li.pending-试灯中 { background: #fff7e6; }
.pending-channel { font-weight: 600; }
.pending-state { color: #475569; }
.pending-hint { color: #1f6feb; }
.pending-release { color: #b42318; font-weight: 600; }
.tag-ok, .tag-warn, .tag-danger, .tag-plain {
  display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 12px;
}
.tag-ok { background: #dcfce7; color: #15803d; }
.tag-warn { background: #fef3c7; color: #b45309; }
.tag-danger { background: #fee2e2; color: #b42318; }
.tag-plain { background: #e2e8f0; color: #475569; }
.waiter-tag { display: inline-block; margin: 0 6px 4px 0; font-size: 12px; color: #b42318; }
</style>
