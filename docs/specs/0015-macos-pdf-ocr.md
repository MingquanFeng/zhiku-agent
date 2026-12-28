# Spec-0015: 扫描版 PDF 本地 Vision OCR 与健康报告文案修正

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. 为无内嵌文本层的扫描版/图片版 PDF 接入 macOS 原生 Apple Vision OCR（零新增第三方 Python/Rust 依赖），使小学课本等扫描版 PDF 能提取文字并切分索引。
  2. 修正 `maintenance.py` 健康检查文案：当文档 `chunk_count == 0` 时不误报“其余内容已正常解析”。
  3. 放宽前端 `pollJob` / `reindexSelectedKb` 轮询超时，避免长时 OCR 导入任务被前端提前中断轮询。
- **明确不做（Non-Goals）**：
  - 不引入 `pytesseract`、`easyocr`、`rapidocr` 等重型第三方依赖或外部付费 OCR API。
  - 非 macOS 平台保持现有行为并优雅降级，不影响既有测试与 CI。
- **影响面清单**：
  - `backend/knowledge/ocr.py`（新增）
  - `backend/knowledge/parsers.py`
  - `backend/knowledge/maintenance.py`
  - `frontend/src/stores/app.ts`
  - `backend/tests/test_import.py`（或新增 OCR 单元测试）

## 2. 方案选型（Plan）
- **采用方案**：
  - 在 `backend/knowledge/ocr.py` 内置一小段使用 `PDFKit` + `Vision`（`VNRecognizeTextRequest`，支持 `zh-Hans`/`zh-Hant`/`en-US`）的 Swift 源码，首次使用时由 `/usr/bin/swiftc` 编译并缓存到系统临时/缓存目录，按页码批量识别并返回 `{page_no: text}` JSON。
  - `PdfParser.parse` 先用 `pypdf` 提取文字；对空文本页，若 OCR 可用则批量识别并按原页码顺序合并 `Block`；若全部页面均提取出文本则标记 `complete`。
- **备选方案与取舍**：
  - 放弃 `tesseract` / `paddleocr`：需要用户额外 brew 安装或下载数百 MB 模型，违反零配置开箱即用原则。
- **安全与权限影响**：纯本地离线 Apple Vision 推理，无网络外发与额外权限申请。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [x] 步骤 1：编写 Spec-0015
- [ ] 步骤 2：实现 `backend/knowledge/ocr.py` 并集成到 `parsers.py`
- [ ] 步骤 3：修正 `maintenance.py` 0 片段提示与 `app.ts` 轮询超时
- [ ] 验收 1：`uv run pytest -q` 与真实扫描 PDF OCR 验证通过
- [ ] 验收 2：`cd frontend && npm run build:app` 构建并自动覆盖 `~/Desktop/Zhiku.app`
