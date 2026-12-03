import { defineStore } from "pinia";

/** 全局应用状态（M-18：状态由 Pinia 管理）。 */
export const useAppStore = defineStore("app", {
  state: () => ({
    backendBase: "http://127.0.0.1:8000",
  }),
});
