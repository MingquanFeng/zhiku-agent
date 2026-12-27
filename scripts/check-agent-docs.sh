#!/usr/bin/env sh
# AI 研发文档门禁自检脚本：限制 AGENTS.md <= 21 行、校验核心档案存在、拦截常见明文密钥泄露
set -eu

MAX_LINES=21
if [ ! -f "AGENTS.md" ]; then
  echo "ERROR: 缺少根目录 AGENTS.md" >&2
  exit 1
fi

LINES=$(wc -l < AGENTS.md | tr -d ' ')
if [ "$LINES" -gt "$MAX_LINES" ]; then
  echo "ERROR: AGENTS.md 当前为 ${LINES} 行（上限 ${MAX_LINES} 行），请将细则拆入 docs/ 分册！" >&2
  exit 1
fi

for req in "docs/modules.yaml" "docs/PITFALLS.md" "docs/01-AI-SAFETY-LOOP.md" "docs/02-ENGINEERING-GUARDRAILS.md" "docs/03-UI-DESIGN-SPEC.md"; do
  if [ ! -f "$req" ]; then
    echo "ERROR: 缺少核心规范档案 $req" >&2
    exit 1
  fi
done

if grep -RInE '(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})' AGENTS.md CLAUDE.md docs/ 2>/dev/null; then
  echo "ERROR: 规范或文档中疑似包含明文密钥，请立即移除！" >&2
  exit 1
fi

echo "OK: AGENTS.md (${LINES}/${MAX_LINES} 行) 与 docs/ 规范门禁检查通过。"
