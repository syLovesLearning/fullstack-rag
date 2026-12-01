<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  createEvalCase, deleteEvalCase, generateEvalCases, listEvalCases, runEvalSuite, updateEvalCase,
  type EvalCase, type RagDocument,
} from '../api/ragClient'

const props = defineProps<{ token: string; docs: RagDocument[]; searchMode: string; topK: number }>()
const cases = ref<EvalCase[]>([])
const targetDocId = ref('')
const genCount = ref(6)
const loading = ref(false)
const withFaithfulness = ref(false)
const summary = ref('')
const newQ = ref('')
const newKw = ref('')
const newAns = ref('')
const newHist = ref('')
const editingId = ref<string | null>(null)
const editQ = ref('')
const editKw = ref('')
const editAns = ref('')

async function loadCases() {
  cases.value = await listEvalCases(props.token)
}

async function handleGenerate() {
  loading.value = true
  try {
    await generateEvalCases(props.token, { doc_id: targetDocId.value || undefined, count: genCount.value })
    await loadCases()
  } finally {
    loading.value = false
  }
}

function parseHist(raw: string): { role: string; content: string }[] {
  const s = raw.trim()
  if (!s) return []
  try { const arr = JSON.parse(s); if (Array.isArray(arr)) return arr } catch { /* fallback lines */ }
  return s.split(/\r?\n/).filter((x) => x.trim()).map((line) => ({ role: 'user', content: line.trim() }))
}

async function handleAdd() {
  if (!newQ.value.trim()) return
  await createEvalCase(props.token, {
    question: newQ.value.trim(), expected_keyword: newKw.value.trim(),
    expected_answer: newAns.value.trim(), context_history: parseHist(newHist.value),
  })
  newQ.value = ''; newKw.value = ''; newAns.value = ''; newHist.value = ''
  await loadCases()
}

function startEdit(c: EvalCase) {
  editingId.value = c.id
  editQ.value = c.question
  editKw.value = c.expected_keyword
  editAns.value = c.expected_answer
}

async function saveEdit(c: EvalCase) {
  await updateEvalCase(props.token, c.id, { question: editQ.value, expected_keyword: editKw.value, expected_answer: editAns.value, category: c.category })
  editingId.value = null
  await loadCases()
}

async function handleDelete(id: string) {
  await deleteEvalCase(props.token, id)
  await loadCases()
}

async function handleRunAll() {
  loading.value = true
  try {
    const res = await runEvalSuite(props.token, props.searchMode, props.topK, withFaithfulness.value)
    cases.value = res.cases
    const fNote = res.faithfulness_rate !== undefined ? ` · 忠实度 ${res.faithful_count}/${res.total} (${(res.faithfulness_rate * 100).toFixed(1)}%)` : ''
    summary.value = `模式 [${props.searchMode}] Top-${props.topK} 命中率：${res.hits}/${res.total} (${(res.hit_rate * 100).toFixed(1)}%)${fNote}`
  } finally {
    loading.value = false
  }
}

onMounted(loadCases)
</script>

<template>
  <div class="eval-wrap">
    <div class="toolbar">
      <select v-model="targetDocId" class="inp">
        <option value="">全部已就绪文档</option>
        <option v-for="d in docs.filter((x) => x.status === 'READY')" :key="d.id" :value="d.id">{{ d.file_name }}</option>
      </select>
      <input v-model.number="genCount" type="number" min="1" max="20" class="inp num" />
      <button class="btn" :disabled="loading" @click="handleGenerate">从切片生成测试题</button>
      <label class="chk"><input v-model="withFaithfulness" type="checkbox" /> 校验忠实度</label>
      <button class="btn btn-primary" :disabled="loading || !cases.length" @click="handleRunAll">一键跑批评测</button>
      <span v-if="summary" class="badge badge-ok">{{ summary }}</span>
    </div>

    <div class="add-row">
      <input v-model="newQ" class="inp flex2" placeholder="新增测试问题（如：第47条经济补偿怎么算？）" />
      <input v-model="newKw" class="inp flex1" placeholder="期望命中关键词/条款" />
      <input v-model="newAns" class="inp flex2" placeholder="参考答案（可选）" />
      <input v-model="newHist" class="inp flex2" placeholder="多轮前置上下文（可选，每行一句或JSON）" />
      <button class="btn btn-primary" @click="handleAdd">+ 添加</button>
    </div>

    <div class="case-list">
      <div v-if="!cases.length" class="empty">暂无测试用例，可点击上方「从切片生成测试题」或手动添加</div>
      <div v-for="c in cases" :key="c.id" class="case-card">
        <template v-if="editingId === c.id">
          <div class="add-row">
            <input v-model="editQ" class="inp flex2" />
            <input v-model="editKw" class="inp flex1" />
            <input v-model="editAns" class="inp flex2" />
            <button class="btn btn-primary" @click="saveEdit(c)">保存</button>
            <button class="btn" @click="editingId = null">取消</button>
          </div>
        </template>
        <template v-else>
          <div class="case-top">
            <strong>{{ c.question }}</strong>
            <div class="ops">
              <span v-if="c.last_hit !== null" class="badge" :class="c.last_hit ? 'badge-ok' : 'badge-err'">
                {{ c.last_hit ? `命中 #${c.last_rank} (${c.last_score})` : '未命中' }}
              </span>
              <span v-if="c.last_faithful !== undefined && c.last_faithful !== null" class="badge" :class="c.last_faithful ? 'badge-ok' : 'badge-err'">
                {{ c.last_faithful ? '忠实通过' : '存在幻觉/越界' }}
              </span>
              <span class="badge badge-muted">{{ c.category }}</span>
              <button class="link-btn" @click="startEdit(c)">编辑</button>
              <button class="del-btn" @click="handleDelete(c.id)">删除</button>
            </div>
          </div>
          <div class="case-sub">
            期望关键词：<code>{{ c.expected_keyword || '-' }}</code> · 参考答案：{{ c.expected_answer || '-' }}
            <span v-if="c.context_history?.length"> · 前置上下文 {{ c.context_history.length }} 条</span>
            <span v-if="c.last_faithful === false && c.last_faithfulness_detail">
              · 告警：{{ (c.last_faithfulness_detail.hallucinated_articles || []).join('、') }}
              {{ (c.last_faithfulness_detail.oob_citations || []).map((x) => `[${x}]`).join('') }}
            </span>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.eval-wrap { display: flex; flex-direction: column; gap: 10px; }
.toolbar, .add-row, .case-top, .ops { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.case-top { justify-content: space-between; }
.inp { padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.inp.num { width: 64px; } .flex1 { flex: 1; min-width: 120px; } .flex2 { flex: 2; min-width: 180px; }
.case-list { display: flex; flex-direction: column; gap: 8px; max-height: 62vh; overflow-y: auto; }
.case-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; display: flex; flex-direction: column; gap: 6px; }
.case-sub { font-size: 12px; color: var(--muted); }
.link-btn, .del-btn { border: none; background: transparent; cursor: pointer; font-size: 12px; }
.link-btn { color: var(--primary); } .del-btn { color: var(--err); }
.empty { text-align: center; color: var(--muted); font-size: 13px; padding: 24px 0; }
</style>
