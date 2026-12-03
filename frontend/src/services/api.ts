/** 后端 REST API 客户端（M-19）。UI 不直接访问向量数据库，一律经由本层。 */

import { useAppStore } from "../stores/app";

export async function getHealth(): Promise<{ status: string }> {
  const app = useAppStore();
  const resp = await fetch(`${app.backendBase}/api/v1/health`);
  if (!resp.ok) {
    throw new Error(`health check failed: ${resp.status}`);
  }
  return resp.json() as Promise<{ status: string }>;
}
