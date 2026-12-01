<script setup lang="ts">
import type { ChatThread } from '../composables/useChatHistory'

export type NavKey = 'hit' | 'kb' | 'cases' | 'graph' | 'chunks' | 'eval'

defineProps<{
  navItems: { key: NavKey; title: string; desc: string }[]
  activeNav: NavKey
  selectedCount: number
  threads: ChatThread[]
  activeThreadId: string
}>()

const emit = defineEmits<{
  (e: 'update:activeNav', val: NavKey): void
  (e: 'createThread'): void
  (e: 'switchThread', id: string): void
  (e: 'deleteThread', id: string): void
  (e: 'clearThreads'): void
}>()
</script>

<template>
  <aside class="sidebar">
    <nav class="nav-menu">
      <button v-for="item in navItems" :key="item.key" class="nav-btn" :class="{ active: activeNav === item.key }" @click="emit('update:activeNav', item.key)">
        <span class="nav-t">{{ item.title }}</span>
        <span class="nav-d">{{ item.desc }}</span>
      </button>
    </nav>
    <div class="scope-box" @click="emit('update:activeNav', 'kb')">
      <strong>检索范围限定</strong>
      <span class="muted">{{ selectedCount ? `已勾选 ${selectedCount} 篇文档` : '全部已就绪文档（点此管理）' }}</span>
    </div>
    <div v-if="activeNav === 'hit'" class="hist-box">
      <div class="hist-head">
        <strong>会话线程 ({{ threads.length }}/10)</strong>
        <button class="mini-btn" @click="emit('createThread')">＋ 新建</button>
      </div>
      <div class="hist-list">
        <div v-for="t in threads" :key="t.id" class="hist-item" :class="{ active: activeThreadId === t.id }" @click="emit('switchThread', t.id)">
          <div class="h-q" :title="t.title">{{ t.title }}</div>
          <div class="h-meta">
            <span>{{ t.messages.length }} 轮 · {{ t.updatedAt }}</span>
            <button class="del-btn" @click.stop="emit('deleteThread', t.id)">删</button>
          </div>
        </div>
      </div>
      <button v-if="threads.some((t) => t.messages.length)" class="clear-btn" @click="emit('clearThreads')">清空全部会话</button>
    </div>
  </aside>
</template>

<style scoped>
.sidebar, .nav-menu, .scope-box, .hist-box, .hist-list { display: flex; flex-direction: column; gap: 8px; }
.nav-menu, .scope-box, .hist-box { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.scope-box { cursor: pointer; font-size: 12px; } .scope-box:hover { border-color: var(--primary); }
.nav-btn { text-align: left; border: 1px solid transparent; background: transparent; padding: 8px 10px; border-radius: 8px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.nav-btn:hover { background: #f8fafc; } .nav-btn.active { background: var(--primary-soft); border-color: #bfdbfe; }
.nav-t { font-size: 13px; font-weight: 600; color: var(--text); } .nav-btn.active .nav-t { color: var(--primary); }
.nav-d, .muted { font-size: 11px; color: var(--muted); }
.hist-head, .h-meta { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.hist-list { max-height: 36vh; overflow-y: auto; }
.hist-item { border: 1px solid var(--border); border-radius: 8px; padding: 7px 8px; cursor: pointer; display: flex; flex-direction: column; gap: 4px; }
.hist-item.active { border-color: var(--primary); background: var(--primary-soft); }
.h-q { font-size: 12px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.h-meta { font-size: 10px; color: var(--muted); } .del-btn { border: none; background: transparent; color: var(--err); cursor: pointer; font-size: 11px; padding: 0; }
.mini-btn, .clear-btn { border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 6px; font-size: 11px; padding: 2px 8px; cursor: pointer; }
.clear-btn { color: var(--muted); margin-top: 4px; }
</style>
