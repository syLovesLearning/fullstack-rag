<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { devLogin, fetchAuthMode, fetchMe, type UserInfo } from './api/client'
import PasscodeGate from './components/PasscodeGate.vue'
import RagWorkspaceView from './views/RagWorkspaceView.vue'

const TOKEN_KEY = 'fullstack_rag_token'
const token = ref(localStorage.getItem(TOKEN_KEY) || '')
const user = ref<UserInfo | null>(null)
const requirePasscode = ref(false)
const ready = ref(false)

function onAuthenticated(auth: { access_token: string; user: UserInfo }) {
  token.value = auth.access_token
  user.value = auth.user
  localStorage.setItem(TOKEN_KEY, auth.access_token)
}

function logout() {
  token.value = ''
  user.value = null
  localStorage.removeItem(TOKEN_KEY)
}

onMounted(async () => {
  try {
    const mode = await fetchAuthMode()
    requirePasscode.value = mode.require_passcode
    if (token.value) {
      try {
        user.value = await fetchMe(token.value)
      } catch {
        logout()
      }
    }
    if (!token.value && !mode.require_passcode) {
      const auth = await devLogin('shenyang', 'admin', ['public', 'engineering'])
      onAuthenticated(auth)
    }
  } finally {
    ready.value = true
  }
})
</script>

<template>
  <div v-if="!ready" class="loading-wrap">正在初始化工作台...</div>
  <PasscodeGate v-else-if="requirePasscode && !token" @authenticated="onAuthenticated" />
  <div v-else>
    <header class="topbar">
      <div class="brand">Fullstack RAG · 知识库工作台</div>
      <div class="user-bar">
        <span v-if="user" class="badge badge-blue">{{ user.username }} ({{ user.role }})</span>
        <button v-if="requirePasscode" class="btn" @click="logout">退出</button>
      </div>
    </header>
    <RagWorkspaceView v-if="token" :token="token" />
  </div>
</template>

<style scoped>
.loading-wrap { min-height: 100vh; display: flex; align-items: center; justify-content: center; color: var(--muted); }
.topbar { height: 54px; padding: 0 20px; background: var(--card); border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }
.brand { font-weight: 700; font-size: 15px; }
.user-bar { display: flex; align-items: center; gap: 10px; }
</style>
