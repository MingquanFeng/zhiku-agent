"""知识笔记管理接口（M-11，PRD 16.4/16.5）。

POST   /api/v1/notes       创建笔记（用户手动新建或从问答/研究沉淀）
GET    /api/v1/notes       笔记列表（按知识库/来源类型过滤）
PATCH  /api/v1/notes/{id}  更新笔记
DELETE /api/v1/notes/{id}  删除笔记
"""

import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.core.llm import OpenAICompatibleLLMClient, get_llm_client
from backend.knowledge import models as km
from backend.knowledge import service as kb_service
from backend.knowledge.embedding import (
    is_kb_local_only,
    is_loopback_url,
    resolve_runtime_settings,
)
from backend.knowledge.retrieval import HybridRetriever, RetrievalQuery
from backend.notes.models import Note

router = APIRouter(prefix="/api/v1/notes", tags=["notes"])

_WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+)(?:\|[^\[\]]+)?\]\]")
NOTE_VERSIONS_KEY = "note_versions_map"


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    knowledge_base_id: int | None = None
    run_id: int | None = None
    origin_type: Literal["user_note", "agent_summary", "agent_research"] = "user_note"
    tags: list[str] = Field(default_factory=list)
    source_citation_ids: list[int] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int | None
    run_id: int | None
    title: str
    content: str
    origin_type: str
    tags: list | None
    source_citation_ids: list | None
    created_at: datetime
    updated_at: datetime


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, db: Session = Depends(get_db)) -> Note:
    if payload.knowledge_base_id is not None:
        if kb_service.get_kb(db, payload.knowledge_base_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    note = Note(
        knowledge_base_id=payload.knowledge_base_id,
        run_id=payload.run_id,
        title=payload.title.strip(),
        content=payload.content,
        origin_type=payload.origin_type,
        tags=payload.tags,
        source_citation_ids=payload.source_citation_ids,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("", response_model=list[NoteOut])
def list_notes(
    knowledge_base_id: int | None = None,
    origin_type: str | None = None,
    tag: str | None = None,
    db: Session = Depends(get_db),
) -> list[Note]:
    stmt = select(Note).order_by(Note.updated_at.desc(), Note.id.desc())
    if knowledge_base_id is not None:
        stmt = stmt.where(Note.knowledge_base_id == knowledge_base_id)
    if origin_type is not None:
        stmt = stmt.where(Note.origin_type == origin_type)
    rows = list(db.scalars(stmt))
    if tag:
        rows = [n for n in rows if tag in (n.tags or [])]
    return rows


def _read_note_versions_map(db: Session) -> dict[str, list[dict]]:
    row = db.scalar(select(km.Setting).where(km.Setting.key == NOTE_VERSIONS_KEY))
    if row is None or not isinstance(row.value, dict):
        return {}
    return {str(k): list(v) for k, v in row.value.items() if isinstance(v, list)}


def _save_note_snapshot(db: Session, note: Note) -> None:
    vmap = _read_note_versions_map(db)
    hist = vmap.get(str(note.id), [])
    next_ver = (int(hist[-1].get("version", 0)) + 1) if hist else 1
    hist.append(
        {
            "version": next_ver,
            "title": note.title,
            "content": note.content,
            "tags": list(note.tags or []),
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    vmap[str(note.id)] = hist[-20:]
    row = db.scalar(select(km.Setting).where(km.Setting.key == NOTE_VERSIONS_KEY))
    if row is None:
        db.add(km.Setting(key=NOTE_VERSIONS_KEY, value=vmap))
    else:
        row.value = vmap


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(
    note_id: int, payload: NoteUpdate, db: Session = Depends(get_db)
) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    updates = payload.model_dump(exclude_unset=True)
    if updates and (
        ("content" in updates and updates["content"] != note.content)
        or ("title" in updates and updates["title"] != note.title)
    ):
        _save_note_snapshot(db, note)
    for k, v in updates.items():
        setattr(note, k, v.strip() if k == "title" and isinstance(v, str) else v)
    db.commit()
    db.refresh(note)
    return note


@router.get("/{note_id}/versions")
def list_note_versions(note_id: int, db: Session = Depends(get_db)) -> list[dict]:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    vmap = _read_note_versions_map(db)
    return list(reversed(vmap.get(str(note.id), [])))


@router.post("/{note_id}/versions/{version_num}/rollback", response_model=NoteOut)
def rollback_note_version(
    note_id: int, version_num: int, db: Session = Depends(get_db)
) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    vmap = _read_note_versions_map(db)
    hist = vmap.get(str(note.id), [])
    target = next((v for v in hist if int(v.get("version", -1)) == version_num), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note version not found")
    _save_note_snapshot(db, note)
    note.title = str(target.get("title") or note.title)
    note.content = str(target.get("content") or note.content)
    if isinstance(target.get("tags"), list):
        note.tags = target["tags"]
    db.commit()
    db.refresh(note)
    return note


@router.get("/{note_id}/backlinks")
def get_note_links_and_backlinks(note_id: int, db: Session = Depends(get_db)) -> dict:
    """解析笔记中的 [[Wiki双链]]，返回正向关联笔记/文档与反向引用此笔记的列表（Spec 0020）。"""
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    stmt = select(Note)
    if note.knowledge_base_id is not None:
        stmt = stmt.where(Note.knowledge_base_id == note.knowledge_base_id)
    all_notes = list(db.scalars(stmt))

    outgoing_names = list(dict.fromkeys(m.strip() for m in _WIKILINK_RE.findall(note.content or "") if m.strip()))
    outgoing_notes: list[dict] = []
    outgoing_docs: list[dict] = []
    if outgoing_names:
        lower_targets = {t.lower() for t in outgoing_names}
        for other in all_notes:
            if other.id != note.id and other.title.strip().lower() in lower_targets:
                outgoing_notes.append({"id": other.id, "title": other.title})
        if note.knowledge_base_id is not None:
            docs = list(
                db.scalars(
                    select(km.Document).where(km.Document.knowledge_base_id == note.knowledge_base_id)
                )
            )
            for d in docs:
                if d.title.strip().lower() in lower_targets:
                    outgoing_docs.append({"id": d.id, "title": d.title, "file_type": d.file_type})

    my_title_low = note.title.strip().lower()
    backlinks: list[dict] = []
    for other in all_notes:
        if other.id == note.id:
            continue
        refs = {m.strip().lower() for m in _WIKILINK_RE.findall(other.content or "")}
        if my_title_low in refs:
            backlinks.append({"id": other.id, "title": other.title, "origin_type": other.origin_type})

    return {
        "note_id": note.id,
        "wikilinks": outgoing_names,
        "outgoing_notes": outgoing_notes,
        "outgoing_documents": outgoing_docs,
        "backlinks": backlinks,
    }


class AiWritingAssistRequest(BaseModel):
    knowledge_base_id: int
    mode: Literal["continue", "outline", "polish", "briefing", "faq", "mindmap", "podcast"] = "continue"
    instruction: str = Field(default="", max_length=1000)
    draft_content: str = Field(default="", max_length=20000)
    save_as_note: bool = False


@router.post("/ai-assist")
def ai_writing_and_studio_assist(
    payload: AiWritingAssistRequest, db: Session = Depends(get_db)
) -> dict:
    """搜-读-写 AI 辅助创作与 NotebookLM 式一键简报/FAQ/思维导图/双人播客生成（Spec 0020）。"""
    kb = kb_service.get_kb(db, payload.knowledge_base_id)
    if kb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")

    search_seed = (payload.instruction.strip() or payload.draft_content.strip()[:120] or kb.name)
    hits = HybridRetriever(db).search(
        RetrievalQuery(
            query=search_seed,
            knowledge_base_ids=[kb.id],
            method="hybrid",
            top_k=6,
            rerank=True,
        )
    ).hits
    if not hits:
        fallback_chunks = list(
            db.scalars(
                select(km.Chunk)
                .where(km.Chunk.knowledge_base_id == kb.id)
                .order_by(km.Chunk.id.asc())
                .limit(6)
            )
        )
        evidence_blocks = [
            f"[{i + 1}] {(' / '.join(c.title_path) if c.title_path else kb.name)}\n{c.content[:420]}"
            for i, c in enumerate(fallback_chunks)
        ]
    else:
        evidence_blocks = [
            f"[{i + 1}] {(' / '.join(h.title_path) if h.title_path else h.source_location.get('document_title') or kb.name)}\n{h.content[:420]}"
            for i, h in enumerate(hits)
        ]

    cfg = resolve_runtime_settings(db)
    client = get_llm_client(cfg)
    if is_kb_local_only(kb) and client.provider == "openai" and not is_loopback_url(cfg.llm_base_url):
        from backend.core.llm import LocalExtractiveLLMClient

        client = LocalExtractiveLLMClient()

    evidence_str = "\n\n".join(evidence_blocks) or "（当前知识库暂无文档内容）"
    dialogue: list[dict] = []

    if isinstance(client, OpenAICompatibleLLMClient) and evidence_blocks:
        mode_prompts = {
            "continue": "请基于知识证据与用户当前草稿，自然续写下一段深度内容，并在引用事实处标注 [n]。",
            "outline": "请基于知识证据生成一份层次清晰、带 [n] 参考来源标注的 Markdown 写作大纲。",
            "polish": "请结合知识库准确术语润色并扩充用户草稿，保持 Markdown 结构清晰。",
            "briefing": "请生成一份高密度《核心知识简报》（含执行摘要、核心脉络、关键事实与引用 [n]）。",
            "faq": "请提炼 5 个最具代表性的核心问题与详尽解答（Q&A 格式，标注来源 [n]）。",
            "mindmap": "请输出一份梳理该知识库/主题全局结构的 Markdown 摘要，并附带一个标准 ```mermaid\\nflowchart LR\\n...``` 结构图代码块。",
            "podcast": (
                "请将上述知识资料改编为一期引人入胜的双人深度播客逐字稿。"
                "严格使用『知微：...』和『博闻：...』交替对话 6~10 轮，语言自然生动、有启发感，紧扣资料事实。"
            ),
        }
        res = client.chat(
            [
                {
                    "role": "system",
                    "content": f"你是知库创作工作室助手。严格基于提供的知识证据创作，禁止编造外部事实。任务：{mode_prompts[payload.mode]}",
                },
                {
                    "role": "user",
                    "content": (
                        f"创作指令：{payload.instruction or payload.mode}\n"
                        f"当前草稿：\n{payload.draft_content[:3000]}\n\n"
                        f"知识证据：\n{evidence_str}"
                    ),
                },
            ],
            temperature=0.35,
            max_tokens=2400,
        )
        generated = res.content.strip()
    else:
        # 离线确定性高质量生成兜底
        snippets = [blk.splitlines()[0] + "：" + " ".join(blk.splitlines()[1:])[:140] for blk in evidence_blocks[:4]]
        if payload.mode == "podcast":
            turns = [
                ("知微", f"欢迎收听知库播客！今天我们围绕「{kb.name}」聊聊最核心的知识脉络。"),
                ("博闻", f"没问题。从库内资料来看，最值得关注的切入点是：{snippets[0] if snippets else kb.name}。"),
            ]
            if len(snippets) > 1:
                turns.append(("知微", f"很有意思！那除此之外，资料里还提到了哪些关键支撑细节？"))
                turns.append(("博闻", f"你看这部分证据：{snippets[1]}。它和前面的主题正好形成了呼应。"))
            if len(snippets) > 2:
                turns.append(("知微", "如果我们要把这些内容应用到实际学习或工作里，重点该抓什么？"))
                turns.append(("博闻", f"核心可以抓这条主线：{snippets[2]}。建议大家结合原文引文深入精读！"))
            generated = "\n\n".join(f"**{spk}**：{txt}" for spk, txt in turns)
        elif payload.mode == "mindmap":
            nodes_md = "\n".join(f'    ROOT["{kb.name}"] --> N{i + 1}["片段要点 {i + 1}"]' for i in range(max(1, len(snippets))))
            generated = f"## {kb.name} 知识结构导图\n\n```mermaid\nflowchart LR\n{nodes_md}\n```\n\n" + "\n".join(f"- {s}" for s in snippets)
        elif payload.mode == "faq":
            generated = f"## 《{kb.name}》核心 FAQ\n\n" + "\n\n".join(
                f"### Q{i + 1}：关于要点 {i + 1} 有哪些关键结论？\n{s} [{i + 1}]" for i, s in enumerate(snippets)
            )
        else:
            generated = f"## 《{kb.name}》知识简报与大纲\n\n" + "\n".join(f"- {s} [{i + 1}]" for i, s in enumerate(snippets))

    if payload.mode == "podcast":
        for raw_ln in generated.splitlines():
            ln = raw_ln.strip().lstrip("-*").strip()
            m = re.match(r"^\*{0,2}(知微|博闻|主持人|嘉宾)[A-B]?\*{0,2}[：:]\s*(.+)$", ln)
            if m:
                spk_name = m.group(1)
                role = "A" if spk_name in {"知微", "主持人"} else "B"
                dialogue.append({"speaker": role, "name": spk_name, "text": m.group(2).strip()})
        if not dialogue and generated:
            dialogue.append({"speaker": "A", "name": "知微", "text": generated[:500]})

    saved_note_id: int | None = None
    if payload.save_as_note and generated:
        title_map = {
            "briefing": f"知识简报：{kb.name}",
            "faq": f"核心 FAQ：{kb.name}",
            "mindmap": f"思维导图：{kb.name}",
            "podcast": f"双人播客稿：{kb.name}",
        }
        n_title = title_map.get(payload.mode, f"AI 创作：{payload.instruction[:30] or kb.name}")
        note = Note(
            knowledge_base_id=kb.id,
            title=n_title,
            content=generated,
            origin_type="agent_summary",
            tags=[payload.mode, "studio"],
            source_citation_ids=[],
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        saved_note_id = note.id

    return {
        "mode": payload.mode,
        "content": generated,
        "dialogue": dialogue,
        "saved_note_id": saved_note_id,
    }


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int, db: Session = Depends(get_db)) -> None:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    db.delete(note)
    db.commit()
