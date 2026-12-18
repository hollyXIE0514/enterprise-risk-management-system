<script setup>
import { taskMode } from '../shared/workbench'
import { onMounted, ref } from 'vue'
import { getPrincipal, setPrincipal, setToken } from '../shared/auth'

const local = window.location.origin === 'http://127.0.0.1:8791'
const preset = ref(local ? 'reviewer' : '')
const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const target = new URLSearchParams(window.location.search).get('next') || '/'
const next = /^\/(?![\\/])/.test(target) ? target : '/'
let already = getPrincipal()

onMounted(() => {
  if (!local && already?.name) username.value = already.name
})

async function submit() {
  error.value = ''
  if (!preset.value && (!username.value || !password.value)) {
    error.value = '请输入用户名与密码'
    return
  }
  loading.value = true
  try {
    const data = preset.value ? { username: preset.value } : { username: username.value, password: password.value }
    const res = await fetch(preset.value ? '/api/workbench/login' : '/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(preset.value ? { 'X-Workbench': 'login' } : {}) },
      body: JSON.stringify(data),
    })
    const body = await res.json()
    if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`)
    setToken(body.token)
    setPrincipal(body.principal)
    window.location.href = next
  } catch (e) {
    error.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

function logout() {
  localStorage.removeItem('dr_token')
  localStorage.removeItem('dr_principal')
  already = null
  window.location.reload()
}
</script>

<template>
  <div class="wrap">
    <form class="card" @submit.prevent="submit">
      <div class="kicker">DERIVREPORT</div>
      <h1>{{ taskMode ? '登录报告工作副本' : '登录' }}</h1>
      <p class="sub">审核、编辑和放行记录会关联到所选账号。</p>
      <template v-if="local">
        <label for="role">本机仿真账号</label>
        <select v-model="preset" id="role" :disabled="loading">
          <option value="reviewer">复核员 · reviewer</option>
          <option value="auditor">审计员 · auditor</option>
          <option value="">手动登录</option>
        </select>
        <p v-if="preset" class="hint">已配置本机凭据，直接点击登录即可。</p>
      </template>
      <template v-if="!preset">
      <label>用户名</label>
      <input v-model="username" autocomplete="username" placeholder="如 zhangsan" />
      <label>密码</label>
      <input v-model="password" type="password" autocomplete="current-password" placeholder="••••••" />
      </template>

      <p v-if="error" class="err">{{ error }}</p>

      <button type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      <p v-if="already?.name" class="hint">
        当前已登录：{{ already.name }}（{{ already.role }}）
        <a href="#" @click.prevent="logout">退出</a>
      </p>
    </form>
  </div>
</template>
