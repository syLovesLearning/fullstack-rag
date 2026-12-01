<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { deleteDocument, listDocumentsPaged, uploadDocument, type RagDocument } from '../api/ragClient'

const props = defineProps<{ token: string; selectedDocIds: string[] }>()
const emit = defineEmits<{
  (e: 'update:selectedDocIds', ids: string[]): void
  (e: 'inspect', doc: RagDocument): void
  (e: 'changed'): void
}>()

const items = ref<RagDocument[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(15)
const keyword = ref('')
const docType = ref<'all' | 'law' | 'case'>('all')
const loading = ref(false)
const uploading = ref(false)
const errMsg = ref('')
let pollTimer: number | null = null

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const hasRunning = computed(() => items.value.some((d) => d.status === 'PENDING' || d.status === 'PROCESSING'))
const FAVOR_LABEL: Record<string, string> = { employee: '偏劳动者', employer: '偏单位', partial: '部分支持' }

async function loadPage(targetPage = page.value) {
  loading.value = true; errMsg.value = ''
  try {
    const res = await listDocumentsPaged(props.token, targetPage, pageSize.value, keyword.value, docType.value)
    items.value = res.items; total.value = res.total; page.value = res.page
  } catch (e) { errMsg.value = e instanceof Error ? e.message : '加载知识库失败' }
  finally { loading.value = false }
}

function toggleSelect(docId: string, checked: boolean) {
  const next = checked ? Array.from(new Set([...props.selectedDocIds, docId])) : props.selectedDocIds.filter((id) => id !== docId)
  emit('update:selectedDocIds', next)
}

async function onUpload(evt: Event) {
  const input = evt.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true; errMsg.value = ''
  try { await uploadDocument(props.token, file); await loadPage(1); emit('changed') }
  catch (e) { errMsg.value = e instanceof Error ? e.message : '上传失败' }
  finally { uploading.value = false; input.value = '' }
}

async function onDelete(docId: string) {
  await deleteDocument(props.token, docId)
  emit('update:selectedDocIds', props.selectedDocIds.filter((id) => id !== docId))
  await loadPage(page.value)
  emit('changed')
}

function setType(t: 'all' | 'law' | 'case') { docType.value = t; void loadPage(1) }

onMounted(() => {
  void loadPage(1)
  pollTimer = window.setInterval(() => { if (hasRunning.value) void loadPage(page.value) }, 2500)
})
onUnmounted(() => { if (pollTimer !== null) clearInterval(pollTimer) })
</script>

<template>
  <div class="kb-wrap">
    <div class="bar">
      <div class="left">
        <input v-model="keyword" class="inp" placeholder="搜索文件名..." @keyup.enter="loadPage(1)" />
        <button class="btn mini" @click="loadPage(1)">搜索</button>
        <button v-for="t in ([['all', '全部'], ['law', '法规条文'], ['case', '裁判案例']] as const)" :key="t[0]" class="pill" :class="{ active: docType === t[0] }" @click="setType(t[0])">{{ t[1] }}</button>
      </div>
      <div class="right">
        <span class="muted">共 {{ total }} 篇 · 已限定 {{ selectedDocIds.length }} 篇</span>
        <button v-if="selectedDocIds.length" class="btn mini" @click="emit('update:selectedDocIds', [])">清空勾选</button>
        <label class="btn btn-primary mini">+ 上传文档
          <input type="file" accept=".pdf,.docx,.doc,.txt,.md,.csv,.json,.log,.py,.ts" hidden :disabled="uploading" @change="onUpload" />
        </label>
      </div>
    </div>
    <p v-if="errMsg" class="err">{{ errMsg }}</p>
    <div class="tbl-box">
      <table class="tbl">
        <thead><tr><th style="width:36px">选</th><th>文件名</th><th>状态 / 切片</th><th>胜败倾向</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-if="!items.length"><td colspan="5" class="empty">{{ loading ? '加载中...' : '暂无匹配文档' }}</td></tr>
          <tr v-for="d in items" :key="d.id">
            <td><input type="checkbox" :checked="selectedDocIds.includes(d.id)" :disabled="d.status !== 'READY'" @change="toggleSelect(d.id, ($event.target as HTMLInputElement).checked)" /></td>
            <td class="fname" :title="d.file_name">{{ d.file_name }}</td>
            <td><span class="badge" :class="d.status === 'READY' ? 'badge-ok' : d.status === 'FAILED' ? 'badge-err' : 'badge-blue'">{{ d.status === 'PROCESSING' ? `${d.processed_chunks}/${d.total_chunks}` : `${d.status} · ${d.total_chunks}块` }}</span></td>
            <td><span v-if="FAVOR_LABEL[d.favor_party]" class="badge badge-favor">{{ FAVOR_LABEL[d.favor_party] }}</span><span v-else class="muted">-</span></td>
            <td class="ops">
              <button v-if="d.status === 'READY'" class="link-btn" @click="emit('inspect', d)">切片</button>
              <button class="del-btn" @click="onDelete(d.id)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pager">
      <button class="btn mini" :disabled="page <= 1 || loading" @click="loadPage(page - 1)">上一页</button>
      <span class="muted">第 {{ page }} / {{ totalPages }} 页（每页 {{ pageSize }} 条）</span>
      <button class="btn mini" :disabled="page >= totalPages || loading" @click="loadPage(page + 1)">下一页</button>
    </div>
  </div>
</template>

<style scoped>
.kb-wrap { display: flex; flex-direction: column; gap: 10px; }
.bar, .left, .right, .pager, .ops { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.left, .right, .ops { justify-content: flex-start; } .pager { justify-content: center; }
.inp { padding: 5px 10px; border: 1px solid var(--border); border-radius: 8px; font-size: 12px; width: 200px; }
.pill { border: 1px solid var(--border); background: #fff; padding: 4px 10px; border-radius: 999px; font-size: 12px; cursor: pointer; }
.pill.active { background: var(--primary-soft); color: var(--primary); border-color: #93c5fd; font-weight: 600; }
.tbl-box { border: 1px solid var(--border); border-radius: 8px; overflow-x: auto; }
.tbl { width: 100%; border-collapse: collapse; font-size: 12px; text-align: left; }
.tbl th, .tbl td { padding: 8px 10px; border-bottom: 1px solid var(--border); }
.tbl th { background: #f8fafc; font-weight: 600; }
.fname { max-width: 380px; word-break: break-all; font-weight: 500; }
.badge-favor { background: #fef3c7; color: #92400e; } .btn.mini { padding: 4px 9px; font-size: 12px; }
.link-btn, .del-btn { border: none; background: transparent; cursor: pointer; font-size: 12px; padding: 0; }
.link-btn { color: var(--primary); } .del-btn { color: var(--err); }
.muted { font-size: 12px; color: var(--muted); } .err { margin: 0; color: var(--err); font-size: 12px; } .empty { text-align: center; color: var(--muted); padding: 20px; }
</style>
