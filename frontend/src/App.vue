<script setup lang="ts">
// zhiku-agent 桌面客户端根组件（M-18）
</script>

<template>
  <router-view />
</template>

<style>
:root {
  font-family: Inter, "PingFang SC", "Hiragino Sans GB", Avenir, Helvetica,
    Arial, sans-serif;
  font-size: 16px;
  line-height: 24px;
  color: #0f0f0f;
  background-color: #f6f6f6;
  -webkit-font-smoothing: antialiased;
}

@media (prefers-color-scheme: dark) {
  :root {
    color: #f6f6f6;
    background-color: #2f2f2f;
  }
}
</style>
