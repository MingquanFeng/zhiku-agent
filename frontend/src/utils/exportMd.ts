/**
 * 前端零依赖 Markdown 文件导出工具（Spec 0019）。
 * 将问答报告或知识笔记以 UTF-8 .md 文件形式触发浏览器/WebView 下载。
 */

import { invoke } from "@tauri-apps/api/core";

export function sanitizeFilename(raw: string, fallback = "zhiku-export"): string {
  const cleaned = raw
    .trim()
    .replace(/[\\/:*?"<>|\r\n]+/g, "_")
    .replace(/\s+/g, " ")
    .slice(0, 64);
  return cleaned || fallback;
}

export function downloadMarkdown(filename: string, content: string): void {
  const safeName = sanitizeFilename(filename);
  const fullName = safeName.endsWith(".md") ? safeName : `${safeName}.md`;
  if ("__TAURI_INTERNALS__" in window) {
    void invoke<boolean>("save_markdown_native", {
      defaultName: fullName,
      content,
    }).catch(() => {
      triggerBrowserDownload(fullName, content);
    });
    return;
  }
  triggerBrowserDownload(fullName, content);
}

function triggerBrowserDownload(fullName: string, content: string): void {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fullName;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
