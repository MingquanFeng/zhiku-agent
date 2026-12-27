<script setup lang="ts">
import { onMounted } from "vue";
import { useAppStore } from "./stores/app";

const app = useAppStore();

onMounted(() => {
  app.initTheme();
  void app.bootstrap();
});
</script>

<template>
  <router-view />
</template>
