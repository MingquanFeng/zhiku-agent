"""第三阶段进阶能力测试（Spec 0019）：EPUB/PPTX/代码解析、目录增量同步与 SQLite 备份恢复。"""

import io
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.api.app import app
from backend.core.db import get_db
from backend.knowledge.models import Base
from backend.knowledge.parsers import get_parser


def _make_sample_epub() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<metadata><dc:title>宋词精选</dc:title><dc:creator>编者</dc:creator></metadata>"
            '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>',
        )
        zf.writestr(
            "OEBPS/ch1.xhtml",
            "<html><body><h1>第一章 豪放派</h1><p>大江东去，浪淘尽，千古风流人物。</p></body></html>",
        )
    return buf.getvalue()


def _make_sample_pptx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            '<?xml version="1.0"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            "<p:cSld><p:spTree><p:sp><p:txBody>"
            "<a:p><a:r><a:t>知库架构总览</a:t></a:r></a:p>"
            "<a:p><a:r><a:t>本地优先、支持混合检索与引用溯源。</a:t></a:r></a:p>"
            "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
        )
    return buf.getvalue()


def test_epub_pptx_and_extended_code_parsers():
    epub_doc = get_parser("songci.epub").parse(_make_sample_epub(), "songci.epub")
    assert epub_doc.quality == "complete"
    assert epub_doc.title == "宋词精选"
    assert epub_doc.author == "编者"
    assert any("豪放派" in b.text for b in epub_doc.blocks)
    assert any("大江东去" in b.text for b in epub_doc.blocks)

    pptx_doc = get_parser("arch.pptx").parse(_make_sample_pptx(), "arch.pptx")
    assert pptx_doc.quality == "complete"
    assert any(b.page == 1 and "知库架构总览" in b.text for b in pptx_doc.blocks)
    assert any("混合检索" in b.text for b in pptx_doc.blocks)

    vue_doc = get_parser("App.vue").parse(b"<script setup>\nfunction init() {}\n</script>", "App.vue")
    assert vue_doc.quality == "complete"
    assert vue_doc.file_type == "vue"


def test_sync_folders_incremental_import_and_skip_unchanged(client, kb_id, tmp_path):
    # 准备同步目录：包含正常文档与应被跳过的 .git 噪声文件
    (tmp_path / "note1.md").write_text("# 第一篇\n本地同步测试内容", encoding="utf-8")
    (tmp_path / "deck.pptx").write_bytes(_make_sample_pptx())
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "ignored.md").write_text("# 不应导入", encoding="utf-8")

    # 绑定同步目录
    put_resp = client.put(
        f"/api/v1/knowledge-bases/{kb_id}/sync-folders",
        json={"folders": [str(tmp_path)]},
    )
    assert put_resp.status_code == 200
    assert len(put_resp.json()["folders"]) == 1

    # 首次同步：应导入 2 个文件（忽略 .git）
    sync1 = client.post(f"/api/v1/knowledge-bases/{kb_id}/sync")
    assert sync1.status_code == 200
    d1 = sync1.json()
    assert d1["scanned_files"] == 2
    assert d1["new_or_changed"] == 2
    assert d1["skipped_unchanged"] == 0
    assert d1["job_id"] is not None

    # 二次同步（无变更）：应全部跳过，不创建新任务
    sync2 = client.post(f"/api/v1/knowledge-bases/{kb_id}/sync")
    assert sync2.status_code == 200
    d2 = sync2.json()
    assert d2["scanned_files"] == 2
    assert d2["new_or_changed"] == 0
    assert d2["skipped_unchanged"] == 2
    assert d2["job_id"] is None

    # 新增一个文件后第三次同步：仅导入新增的 1 篇
    (tmp_path / "book.epub").write_bytes(_make_sample_epub())
    sync3 = client.post(f"/api/v1/knowledge-bases/{kb_id}/sync")
    assert sync3.status_code == 200
    d3 = sync3.json()
    assert d3["scanned_files"] == 3
    assert d3["new_or_changed"] == 1
    assert d3["skipped_unchanged"] == 2


def test_sqlite_backup_and_safe_restore(tmp_path):
    db_file = tmp_path / "test_zhiku.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as tc:
            # 创建初始知识库
            r1 = tc.post("/api/v1/knowledge-bases", json={"name": "备份前知识库"})
            assert r1.status_code == 201

            # 创建备份
            bk = tc.post("/api/v1/settings/backups")
            assert bk.status_code == 201
            backup_name = bk.json()["filename"]
            assert backup_name.endswith(".db")

            # 创建第二个知识库（后续将被恢复回退）
            r2 = tc.post("/api/v1/knowledge-bases", json={"name": "备份后新增库"})
            assert r2.status_code == 201
            assert len(tc.get("/api/v1/knowledge-bases").json()) == 2

            # 路径穿越必须被拒绝
            bad = tc.post("/api/v1/settings/backups/restore", json={"filename": "../test_zhiku.db"})
            assert bad.status_code == 400

            # 正常恢复
            restored = tc.post("/api/v1/settings/backups/restore", json={"filename": backup_name})
            assert restored.status_code == 200
            assert restored.json()["pre_restore_backup"].startswith("pre_restore_")

            # 恢复后应回到只有 1 个知识库的状态
            kbs = tc.get("/api/v1/knowledge-bases").json()
            assert len(kbs) == 1
            assert kbs[0]["name"] == "备份前知识库"

            # 备份列表应包含原备份与恢复前自动快照
            backups = tc.get("/api/v1/settings/backups").json()
            assert len(backups) >= 2
    finally:
        if prev is not None:
            app.dependency_overrides[get_db] = prev
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()
