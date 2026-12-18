<script setup>
import { onMounted, ref } from 'vue'
import { getPrincipal, setPrincipal, setToken } from '../shared/auth'

const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const next = new URLSearchParams(window.location.search).get('next') || '/'
let already = getPrincipal()

onMounted(() => {
  if (already?.name) username.value = already.name
})

async function submit() {
  error.value = ''
  if (!username.value || !password.value) {
    error.value = '请输入用户名与密码'
    return
  }
  loading.value = true
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: username.value, password: password.value }),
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
      <h1>登录</h1>
      <p class="sub">审核、编辑、撤销等操作需要身份；签名与放行记录将绑定到你的账号。</p>

      <label>用户名</label>
      <input v-model="username" autocomplete="username" placeholder="如 zhangsan" />
      <label>密码</label>
      <input v-model="password" type="password" autocomplete="current-password" placeholder="••••••" />

      <p v-if="error" class="err">{{ error }}</p>

      <button type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      <p v-if="already?.name" class="hint">
        当前已登录：{{ already.name }}（{{ already.role }}）
        <a href="#" @click.prevent="logout">退出</a>
      </p>
    </form>
  </div>
</template>
