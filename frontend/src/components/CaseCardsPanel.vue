<script setup lang="ts">
// 013b 法条卡 + 案例卡分组面板：胜败立场徽章、法条胶囊、关键事实、判项金额，整块支持折叠。
import { computed, ref } from 'vue'
import type { CaseCard } from '../api/ragClient'

const props = defineProps<{ cards: CaseCard[] }>()
const collapsed = ref(false)
const lawCards = computed(() => props.cards.filter((c) => c.card_type === 'law'))
const caseCards = computed(() => props.cards.filter((c) => c.card_type !== 'law'))
const FAVOR_ZH: Record<string, { text: string; cls: string }> = {
  employee: { text: '劳动者胜诉', cls: 'favor-employee' },
  employer: { text: '用人单位胜诉', cls: 'favor-employer' },
  partial: { text: '部分支持', cls: 'favor-partial' },
  none: { text: '双方均无违法', cls: 'favor-none' },
  unknown: { text: '立场不明', cls: 'favor-unknown' },
}
const favorOf = (v: string) => FAVOR_ZH[v] || FAVOR_ZH.unknown
const stripMd = (name: string) => name.replace(/\.md$/i, '')
</script>

<template>
  <section v-if="cards.length" class="case-cards">
    <header class="cards-head" @click="collapsed = !collapsed">
      <strong>法条 / 案例卡片（{{ cards.length }}）</strong>
      <span class="fold">{{ collapsed ? '展开' : '折叠' }}</span>
    </header>
    <div v-show="!collapsed" class="cards-body">
      <div v-if="lawCards.length" class="card-group">
        <h4>法条卡（{{ lawCards.length }}）</h4>
        <article v-for="(c, i) in lawCards" :key="`law-${i}`" class="card law-card">
          <div class="card-title">《{{ stripMd(c.file_name) }}》</div>
          <div v-if="c.citations.length" class="pills">
            <span v-for="(a, j) in c.citations" :key="j" class="pill law-pill">{{ a }}</span>
          </div>
        </article>
      </div>
      <div v-if="caseCards.length" class="card-group">
        <h4>案例卡（{{ caseCards.length }}）</h4>
        <article v-for="(c, i) in caseCards" :key="`case-${i}`" class="card case-card">
          <div class="card-title">
            <span class="case-name">{{ c.file_name }}</span>
            <span class="badge" :class="favorOf(c.favor_party).cls">{{ favorOf(c.favor_party).text }}</span>
          </div>
          <div v-if="c.favor_reason" class="favor-reason">裁判倾向：{{ c.favor_reason }}</div>
          <div v-if="c.citations.length" class="pills">
            <span v-for="(a, j) in c.citations" :key="j" class="pill cite-pill-static">{{ a }}</span>
          </div>
          <ul v-if="c.key_facts.length" class="facts">
            <li v-for="(f, j) in c.key_facts" :key="j">关键事实：{{ f }}</li>
          </ul>
          <ul v-if="c.outcomes.length" class="outcomes">
            <li v-for="(o, j) in c.outcomes" :key="j">判项：{{ o }}</li>
          </ul>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.case-cards { margin-top: 8px; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }
.cards-head { display: flex; justify-content: space-between; align-items: center; padding: 6px 10px; background: #eff6ff; cursor: pointer; user-select: none; }
.cards-head strong { font-size: 12px; color: var(--primary); }
.fold { font-size: 11px; color: var(--muted); }
.cards-body { padding: 8px 10px; display: flex; flex-direction: column; gap: 8px; }
.card-group h4 { margin: 0 0 4px; font-size: 11px; color: var(--muted); font-weight: 600; }
.card { border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; background: #fff; display: flex; flex-direction: column; gap: 4px; }
.law-card { border-color: #bfdbfe; background: #f8fbff; }
.card-title { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600; flex-wrap: wrap; }
.case-name { color: var(--text); }
.badge { font-size: 10px; padding: 1px 8px; border-radius: 999px; font-weight: 600; }
.favor-employee { background: #dcfce7; color: #166534; }
.favor-employer { background: #fee2e2; color: #991b1b; }
.favor-partial { background: #fef9c3; color: #854d0e; }
.favor-none, .favor-unknown { background: #f1f5f9; color: var(--muted); }
.favor-reason, .facts, .outcomes { margin: 0; font-size: 11px; color: var(--muted); line-height: 1.5; }
.facts, .outcomes { padding-left: 16px; }
.pills { display: flex; flex-wrap: wrap; gap: 4px; }
.pill { font-size: 10px; border-radius: 6px; padding: 0 6px; border: 1px solid; }
.law-pill { border-color: #93c5fd; background: #eff6ff; color: var(--primary); }
.cite-pill-static { border-color: #bfdbfe; background: #f0f7ff; color: var(--primary); }
</style>
