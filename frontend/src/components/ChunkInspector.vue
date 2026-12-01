<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { listDocumentChunks, type ChunkItem, type RagDocument } from '../api/ragClient'

const props = defineProps<{ token: string; doc: RagDocument | null }>()
const chunks = ref<ChunkItem[]>([])
const loading = ref(false)
const keyword = ref('')
const errMsg = ref('')

const filteredChunks = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return chunks.value
  return chunks.value.filter((c) => c.content.toLowerCase().includes(kw))
})

watch(
  () => props.doc?.id,
  async (docId) => {
    chunks.value = []
    errMsg.value = ''
    if (!docId) return
    loading.value = true
    try {
      chunks.value = await listDocumentChunks(props.token, docId, 200)
    } catch (e) {
      errMsg.value = e instanceof Error ? e.message : '加载切片失败'
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)
</script>

<template>
  <div class="inspector">
    <div v-if="!doc" class="empty">请在左侧点击任意已就绪文档的「切片」按钮查看分块结果</div>
    <template v-else>
      <div class="bar">
        <strong>{{ doc.file_name }} · 共 {{ chunks.length }} 块</strong>
        <input v-model="keyword" class="filter-inp" placeholder="按关键词过滤切片..." />
      </div>
      <p v-if="errMsg" class="err">{{ errMsg }}</p>
      <div v-if="loading" class="empty">加载切片中...</div>
      <div v-else class="chunk-list">
        <div v-for="c in filteredChunks" :key="c.id" class="chunk-card">
          <div class="chunk-head">
            <span class="badge badge-blue">#{{ c.chunk_index }}</span>
            <span class="muted">{{ c.char_count }} 字符</span>
          </div>
          <p>{{ c.content }}</p>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.inspector { display: flex; flex-direction: column; gap: 10px; }
.bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.filter-inp { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; width: 220px; }
.chunk-list { display: flex; flex-direction: column; gap: 8px; max-height: 68vh; overflow-y: auto; }
.chunk-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; }
.chunk-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; font-size: 12px; }
.chunk-card p { margin: 0; font-size: 13px; color: #334155; white-space: pre-wrap; line-height: 1.55; }
.muted { color: var(--muted); }
.err { margin: 0; color: var(--err); font-size: 13px; }
.empty { color: var(--muted); font-size: 13px; text-align: center; padding: 32px 0; }
</style>
