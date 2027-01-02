<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    subtitle?: string;
    maxWidth?: "sm" | "md" | "lg";
    closeable?: boolean;
  }>(),
  {
    subtitle: "",
    maxWidth: "md",
    closeable: true,
  },
);

const emit = defineEmits<{
  close: [];
}>();

const dialogRef = ref<HTMLElement | null>(null);
const titleId = `zk-modal-title-${Math.random().toString(36).slice(2, 8)}`;

function requestClose() {
  if (!props.closeable) return;
  emit("close");
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && props.open) {
    requestClose();
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      window.addEventListener("keydown", handleKeydown);
      await nextTick();
      const firstInput = dialogRef.value?.querySelector<HTMLElement>(
        "input:not([disabled]), textarea:not([disabled]), select:not([disabled])",
      );
      firstInput?.focus();
    } else {
      window.removeEventListener("keydown", handleKeydown);
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <Teleport to="body">
    <Transition name="zk-modal">
      <div
        v-if="open"
        class="modal-backdrop"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        @click.self="requestClose"
      >
        <div ref="dialogRef" class="modal-panel" :class="`size-${maxWidth}`">
          <header class="modal-header">
            <h2 :id="titleId" class="modal-title">{{ title }}</h2>
            <p v-if="subtitle" class="modal-subtitle">{{ subtitle }}</p>
            <button
              v-if="closeable"
              type="button"
              class="modal-close"
              aria-label="关闭弹窗"
              @click="requestClose"
            >
              <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                <path d="M18 6L6 18M6 6l12 12" />
              </svg>
            </button>
          </header>

          <div class="modal-body">
            <slot />
          </div>

          <footer v-if="$slots.footer" class="modal-footer">
            <slot name="footer" />
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--sp-6);
  background: var(--modal-scrim);
  backdrop-filter: blur(4px);
}

.modal-panel {
  position: relative;
  width: 100%;
  max-height: calc(100vh - 48px);
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  color: var(--text-primary);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--modal-shadow);
  overflow: hidden;
}

.modal-panel.size-sm {
  max-width: 420px;
}

.modal-panel.size-md {
  max-width: 520px;
}

.modal-panel.size-lg {
  max-width: 640px;
}

/* 铁律 03：右侧预留 20 + 32 + 12 = 64px 精确避让绝对定位关闭按钮 */
.modal-header {
  position: relative;
  padding: var(--sp-5) 64px var(--sp-4) var(--sp-6);
  border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.modal-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.35;
}

.modal-subtitle {
  margin: var(--sp-1) 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

.modal-close {
  position: absolute;
  top: var(--sp-4);
  right: var(--sp-5);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.modal-close:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.modal-body {
  padding: var(--sp-5) var(--sp-6);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.modal-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--sp-2);
  padding: var(--sp-4) var(--sp-6);
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  flex-shrink: 0;
}

.icon {
  width: 16px;
  height: 16px;
}

.zk-modal-enter-active,
.zk-modal-leave-active {
  transition: opacity 180ms cubic-bezier(0.2, 0, 0, 1);
}

.zk-modal-enter-active .modal-panel,
.zk-modal-leave-active .modal-panel {
  transition: transform 200ms var(--ease-spring), opacity 180ms ease;
}

.zk-modal-enter-from,
.zk-modal-leave-to {
  opacity: 0;
}

.zk-modal-enter-from .modal-panel,
.zk-modal-leave-to .modal-panel {
  opacity: 0;
  transform: scale(0.96) translateY(6px);
}
</style>
