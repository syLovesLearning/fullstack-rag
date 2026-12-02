<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { estimateCompensation, type CompensationResult } from '../api/compensationClient'

const props = defineProps<{ token: string; slots?: Record<string, string> }>()

const form = reactive({
  tenure_text: '',
  salary_text: '',
  termination_reason: '',
  without_notice: false,
  local_avg_salary: '' as string | number,
})

const result = ref<CompensationResult | null>(null)
const loading = ref(false)
const errMsg = ref('')

// 007 案情槽位自动回填（仍可在表单内手动微调）
watch(
  () => props.slots,
  (slots) => {
    if (!slots) return
    form.tenure_text = slots.tenure || form.tenure_text
    form.salary_text = slots.salary || form.salary_text
    form.termination_reason = slots.termination_reason || form.termination_reason
  },
  { immediate: true, deep: true },
)

async function run() {
  if (loading.value) return
  loading.value = true
  errMsg.value = ''
  try {
    result.value = await estimateCompensation(props.token, {
      tenure_text: form.tenure_text.trim(),
      salary_text: form.salary_text.trim(),
      termination_reason: form.termination_reason.trim(),
      without_notice: form.without_notice,
      local_avg_salary: form.local_avg_salary === '' ? null : Number(form.local_avg_salary),
    })
  } catch (e) {
    errMsg.value = e instanceof Error ? e.message : '试算失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="comp-card">
    <div class="head">
      <strong>赔偿金确定性试算</strong>
      <span class="muted">纯规则计算 · 结果可审计</span>
    </div>
    <div class="grid">
      <label>工龄 <input v-model="form.tenure_text" placeholder="如 3年 / 2年3个月 / 5个月" /></label>
      <label>月薪 <input v-model="form.salary_text" placeholder="如 8000 / 8k / 1.5万" /></label>
      <label class="wide">解除/争议原因 <input v-model="form.termination_reason" placeholder="如 违法辞退 / 裁员 / 未签劳动合同" /></label>
      <label>当地社平 (可选) <input v-model="form.local_avg_salary" type="number" min="0" placeholder="用于 3 倍封顶" /></label>
      <label class="chk"><input v-model="form.without_notice" type="checkbox" /> 未提前 30 日通知（计 N+1）</label>
    </div>
    <div class="actions">
      <button class="btn btn-primary" :disabled="loading" @click="run">{{ loading ? '试算中…' : '试算赔偿金' }}</button>
      <span v-if="errMsg" class="err">{{ errMsg }}</span>
    </div>
    <div v-if="result" class="result">
      <div class="total">合计 <b>{{ result.total_amount }}</b> 元</div>
      <div class="formula">{{ result.formula }}</div>
      <div class="tags">
        <span v-if="result.capped" class="tag warn">触发 3 倍社平封顶</span>
        <span class="tag">倍数 {{ result.multiplier }}</span>
        <span class="tag">年限 {{ result.capped_years }}</span>
        <span class="tag">基数 {{ result.capped_salary }}</span>
        <span v-if="result.notice_pay" class="tag">代通知金 {{ result.notice_pay }}</span>
      </div>
      <div v-if="result.legal_basis.length" class="basis">
        <span class="label">法条依据：</span>
        <span v-for="(b, i) in result.legal_basis" :key="i" class="law">{{ b }}</span>
      </div>
      <ul v-if="result.notes.length" class="notes">
        <li v-for="(n, i) in result.notes" :key="i">{{ n }}</li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.comp-card { border: 1px solid var(--border); border-radius: 10px; background: #fff; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
.head, .actions, .tags, .basis { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.head { justify-content: space-between; } .head strong { font-size: 13px; }
.muted, .label { font-size: 11px; color: var(--muted); }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.grid label { display: flex; flex-direction: column; gap: 3px; font-size: 11px; color: var(--muted); }
.grid label.wide, .grid label.chk { grid-column: 1 / -1; }
.grid label.chk { flex-direction: row; align-items: center; gap: 4px; }
.grid input { padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; }
.result { border-top: 1px dashed var(--border); padding-top: 8px; display: flex; flex-direction: column; gap: 6px; }
.total { font-size: 13px; } .total b { color: #b91c1c; font-size: 16px; }
.formula { font-size: 12px; color: #334155; background: #f8fafc; border-radius: 6px; padding: 6px 8px; word-break: break-all; }
.tag { font-size: 11px; background: #eff6ff; color: var(--primary); border-radius: 999px; padding: 1px 8px; }
.tag.warn { background: #fef3c7; color: #92400e; }
.law { font-size: 11px; background: #f0fdf4; color: #166534; border-radius: 4px; padding: 1px 6px; }
.notes { margin: 0; padding-left: 16px; font-size: 11px; color: #92400e; }
.err { font-size: 11px; color: var(--err); }
</style>