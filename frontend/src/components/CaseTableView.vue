<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { reextractDocument, type RagDocument } from '../api/ragClient'

const props = defineProps<{ token: string; docs: RagDocument[]; onRefresh: () => Promise<void>; onInspect: (doc: RagDocument) => void }>()
const filterFavor = ref<'all' | 'employee' | 'employer' | 'partial' | 'issue'>('all')
const keyword = ref('')
const page = ref(1)
const pageSize = 15
const busyId = ref<string | null>(null)
const errMsg = ref('')

const FAVOR_TEXT: Record<string, string> = { employee: '偏劳动者', employer: '偏用人单位', partial: '部分支持', unknown: '待判定' }
const INIT_TEXT: Record<string, string> = { employee: '劳动者发起', employer: '单位发起', both: '双方互诉', unknown: '未知' }
const VERDICT_TEXT: Record<string, string> = { supported: '支持', partial: '部分支持', rejected: '驳回', withdrawn: '撤回', unknown: '待定' }

const caseDocs = computed(() => props.docs.filter((d) => !/^L\d+[-_]/.test(d.file_name) && !d.file_name.startsWith('中华人民共和国') && !d.file_name.startsWith('最高人民法院')))
const filteredDocs = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return caseDocs.value.filter((d) => {
    if (filterFavor.value === 'issue' && !(d.status !== 'READY' || d.favor_party === 'unknown')) return false
    if (filterFavor.value !== 'all' && filterFavor.value !== 'issue' && d.favor_party !== filterFavor.value) return false
    return !kw || d.file_name.toLowerCase().includes(kw) || (d.favor_reason || '').toLowerCase().includes(kw)
  })
})
const totalPages = computed(() => Math.max(1, Math.ceil(filteredDocs.value.length / pageSize)))
const pagedDocs = computed(() => filteredDocs.value.slice((page.value - 1) * pageSize, page.value * pageSize))

watch([filterFavor, keyword], () => { page.value = 1 })

async function handleReextract(doc: RagDocument) {
  if (busyId.value) return
  busyId.value = doc.id; errMsg.value = ''
  try { await reextractDocument(props.token, doc.id); await props.onRefresh() }
  catch (e) { errMsg.value = `${doc.file_name} 重试失败: ${e instanceof Error ? e.message : '未知错误'}` }
  finally { busyId.value = null }
}
</script>

<template>
  <div class="case-wrap">
    <div class="bar">
      <div class="tabs">
        <input v-model="keyword" class="inp" placeholder="过滤案例文件名 / 胜败依据..." />
        <button class="pill" :class="{ active: filterFavor === 'all' }" @click="filterFavor = 'all'">全部 ({{ caseDocs.length }})</button>
        <button class="pill" :class="{ active: filterFavor === 'employee' }" @click="filterFavor = 'employee'">偏劳动者</button>
        <button class="pill" :class="{ active: filterFavor === 'employer' }" @click="filterFavor = 'employer'">偏单位</button>
        <button class="pill" :class="{ active: filterFavor === 'partial' }" @click="filterFavor = 'partial'">部分支持</button>
        <button class="pill" :class="{ active: filterFavor === 'issue' }" @click="filterFavor = 'issue'">异常/待抽</button>
      </div>
      <button class="btn mini" @click="onRefresh">刷新列表</button>
    </div>
    <p v-if="errMsg" class="err">{{ errMsg }}</p>
    <div class="tbl-wrap">
      <table class="tbl">
        <thead><tr><th>案例文档</th><th>发起者 &amp; 胜败</th><th>诉求 → 事实 → 法条 → 判定结果</th><th>违法行为</th><th>周期 / 成本</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="d in pagedDocs" :key="d.id">
            <td class="fname-col"><div class="cell-stack"><div class="fname-txt" :title="d.file_name">{{ d.file_name }}</div><span class="badge" :class="d.status === 'READY' ? 'badge-ok' : 'badge-err'">{{ d.status }} · {{ d.total_chunks }}块</span></div></td>
            <td class="favor-col">
              <div class="tag-row">
                <span v-if="d.case_detail?.initiator" class="badge f-init">{{ INIT_TEXT[d.case_detail.initiator] || '未知' }}</span>
                <span class="badge" :class="'f-' + (d.favor_party || 'unknown')">{{ FAVOR_TEXT[d.favor_party] || '待判定' }}</span>
              </div>
              <div class="reason">{{ d.favor_reason || d.error_msg || '-' }}</div>
            </td>
            <td>
              <div v-if="d.case_detail?.claim_items?.length" class="claim-list">
                <div v-for="(it, i) in d.case_detail.claim_items" :key="i" class="claim-card">
                  <div><span class="v-tag" :class="'v-' + it.verdict">{{ VERDICT_TEXT[it.verdict] || it.verdict }}</span> <strong>{{ it.claim }}</strong></div>
                  <div v-if="it.key_fact" class="sub">事实：{{ it.key_fact }}</div>
                  <div v-if="it.citation" class="sub">依据：{{ it.citation }}</div>
                  <div v-if="it.outcome" class="sub out">结果：{{ it.outcome }}</div>
                </div>
              </div>
              <span v-else class="muted">-</span>
            </td>
            <td class="illegal-col">
              <template v-if="d.case_detail?.illegal_acts?.length">
                <span class="badge f-employer">{{ d.case_detail.illegal_party === 'employer' ? '单位违法' : '劳动者违规' }}</span>
                <ul class="mini-ul"><li v-for="(a, i) in d.case_detail.illegal_acts" :key="i">{{ a }}</li></ul>
              </template>
              <span v-else class="muted">未认定违法</span>
            </td>
            <td class="cost-col">
              <div v-if="d.case_detail?.duration_note">{{ d.case_detail.duration_note }}</div>
              <div v-if="d.case_detail?.hearing_count != null">开庭：{{ d.case_detail.hearing_count }} 次</div>
              <div v-if="d.case_detail?.court_fee">{{ d.case_detail.court_fee }}</div>
              <span v-if="!d.case_detail?.duration_note && !d.case_detail?.court_fee" class="muted">-</span>
            </td>
            <td class="ops-col"><div class="cell-stack"><button v-if="d.status === 'READY'" class="btn mini" :disabled="busyId === d.id" @click="handleReextract(d)">{{ busyId === d.id ? '抽取中...' : '重新抽取' }}</button><button v-if="d.status === 'READY'" class="link-btn" @click="onInspect(d)">切片</button></div></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pager">
      <button class="btn mini" :disabled="page <= 1" @click="page--">上一页</button>
      <span class="muted">第 {{ page }} / {{ totalPages }} 页（筛选后共 {{ filteredDocs.length }} 案）</span>
      <button class="btn mini" :disabled="page >= totalPages" @click="page++">下一页</button>
    </div>
  </div>
</template>

<style scoped>
.case-wrap { display: flex; flex-direction: column; gap: 10px; }
.bar, .tabs, .tag-row, .pager { display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }
.tag-row { justify-content: flex-start; } .pager { justify-content: center; }
.inp { padding: 4px 9px; border: 1px solid var(--border); border-radius: 8px; font-size: 12px; width: 185px; }
.pill { border: 1px solid var(--border); background: #fff; padding: 4px 10px; border-radius: 999px; font-size: 12px; cursor: pointer; }
.pill.active { background: var(--primary-soft); color: var(--primary); border-color: #93c5fd; font-weight: 600; }
.tbl-wrap { width: 100%; overflow-x: auto; border: 1px solid var(--border); border-radius: 8px; }
.tbl { width: 100%; border-collapse: collapse; font-size: 12px; text-align: left; }
.tbl th, .tbl td { padding: 9px; border-bottom: 1px solid var(--border); vertical-align: top; }
.tbl th { background: #f8fafc; font-weight: 600; white-space: nowrap; }
.cell-stack { display: flex; flex-direction: column; gap: 5px; align-items: flex-start; }
.fname-col { width: 165px; min-width: 150px; } .fname-txt { word-break: break-all; font-weight: 500; }
.favor-col, .cost-col, .illegal-col { min-width: 125px; max-width: 180px; } .ops-col { width: 84px; white-space: nowrap; }
.reason, .sub { font-size: 11px; color: var(--muted); margin-top: 2px; } .sub.out { color: var(--text); }
.claim-list { display: flex; flex-direction: column; gap: 6px; min-width: 260px; max-width: 390px; }
.claim-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.v-tag { display: inline-block; font-size: 10px; padding: 1px 5px; border-radius: 4px; margin-right: 4px; }
.v-supported { background: #dcfce7; color: #166534; } .v-partial { background: #fef3c7; color: #92400e; }
.v-rejected { background: #fee2e2; color: #991b1b; } .v-withdrawn { background: #e2e8f0; color: #475569; }
.mini-ul { margin: 4px 0 0; padding-left: 15px; font-size: 11px; }
.f-init { background: #e0e7ff; color: #3730a3; } .f-employee { background: #dcfce7; color: #166534; }
.f-employer { background: #fee2e2; color: #991b1b; } .f-partial { background: #fef3c7; color: #92400e; } .f-unknown { background: #f1f5f9; color: #475569; }
.btn.mini { padding: 3px 8px; font-size: 11px; } .link-btn { border: none; background: transparent; color: var(--primary); cursor: pointer; font-size: 11px; padding: 0; }
.err { margin: 0; color: var(--err); font-size: 12px; } .muted { color: var(--muted); font-size: 12px; }
</style>
