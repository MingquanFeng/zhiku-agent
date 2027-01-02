"""macOS 原生 Apple Vision PDF OCR（零第三方依赖，仅在扫描/无文本页触发）。"""

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_COMPILE_LOCK = threading.Lock()
_CACHED_BIN: Path | None = None

_SWIFT_OCR_SOURCE = r"""
import CoreGraphics
import Foundation
import PDFKit
import Vision

func renderPageImage(_ page: PDFPage, scale: CGFloat = 2.0) -> CGImage? {
    let bounds = page.bounds(for: .mediaBox)
    let width = max(1, Int(bounds.width * scale))
    let height = max(1, Int(bounds.height * scale))
    let colorSpace = CGColorSpaceCreateDeviceRGB()
    guard let ctx = CGContext(
        data: nil,
        width: width,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: 0,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else {
        return nil
    }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -bounds.origin.x, y: -bounds.origin.y)
    page.draw(with: .mediaBox, to: ctx)
    return ctx.makeImage()
}

func recognizeText(in image: CGImage) -> String {
    var lines: [String] = []
    let request = VNRecognizeTextRequest { req, _ in
        guard let results = req.results as? [VNRecognizedTextObservation] else { return }
        for obs in results {
            if let top = obs.topCandidates(1).first {
                let text = top.string.trimmingCharacters(in: .whitespacesAndNewlines)
                if !text.isEmpty {
                    lines.append(text)
                }
            }
        }
    }
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]

    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    try? handler.perform([request])
    return lines.joined(separator: "\n")
}

let args = CommandLine.arguments
if args.count == 3 && args[1] == "--image" {
    let imgUrl = URL(fileURLWithPath: args[2])
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]
    let handler = VNImageRequestHandler(url: imgUrl, options: [:])
    try? handler.perform([request])
    let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    let out = ["text": lines.joined(separator: "\n")]
    if let data = try? JSONSerialization.data(withJSONObject: out, options: []),
       let json = String(data: data, encoding: .utf8) {
        print(json)
    } else {
        print("{}")
    }
    exit(0)
}
if args.count < 3 {
    fputs("Usage: pdf_ocr <pdf_path> <comma_separated_pages> | pdf_ocr --image <img_path>\n", stderr)
    exit(2)
}

let pdfPath = args[1]
let pageNos = args[2]
    .split(separator: ",")
    .compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }

guard let doc = PDFDocument(url: URL(fileURLWithPath: pdfPath)) else {
    fputs("Cannot open PDF: \(pdfPath)\n", stderr)
    exit(1)
}

var result: [String: String] = [:]
for pageNo in pageNos {
    let idx = pageNo - 1
    guard idx >= 0, idx < doc.pageCount, let page = doc.page(at: idx) else { continue }
    autoreleasepool {
        if let cgImage = renderPageImage(page) {
            let text = recognizeText(in: cgImage)
            if !text.isEmpty {
                result[String(pageNo)] = text
            }
        }
    }
}

if let data = try? JSONSerialization.data(withJSONObject: result, options: []),
   let json = String(data: data, encoding: .utf8) {
    print(json)
} else {
    print("{}")
}
"""


def is_ocr_available() -> bool:
    """检查当前环境是否支持本地 macOS Vision OCR。"""
    if sys.platform != "darwin":
        return False
    if os.environ.get("ZHIKU_DISABLE_OCR") == "1":
        return False
    if _CACHED_BIN is not None and _CACHED_BIN.is_file():
        return True
    return shutil.which("swiftc") is not None


def _ensure_ocr_binary() -> Path | None:
    """按需编译并缓存 Swift Vision OCR 辅助程序。"""
    global _CACHED_BIN
    if _CACHED_BIN is not None and _CACHED_BIN.is_file():
        return _CACHED_BIN

    with _COMPILE_LOCK:
        if _CACHED_BIN is not None and _CACHED_BIN.is_file():
            return _CACHED_BIN
        swiftc = shutil.which("swiftc")
        if not swiftc:
            return None

        cache_dir = Path(tempfile.gettempdir()) / "zhiku-ocr-bin"
        cache_dir.mkdir(parents=True, exist_ok=True)
        src_path = cache_dir / "pdf_ocr_v2.swift"
        bin_path = cache_dir / "pdf_ocr_v2"

        if not bin_path.is_file():
            src_path.write_text(_SWIFT_OCR_SOURCE, encoding="utf-8")
            proc = subprocess.run(
                [swiftc, "-O", str(src_path), "-o", str(bin_path)],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            if proc.returncode != 0:
                logger.warning("compile pdf_ocr failed: %s", proc.stderr.strip())
                return None

        _CACHED_BIN = bin_path
        return bin_path


def ocr_pdf_pages(pdf_path: Path, page_numbers: list[int]) -> dict[int, str]:
    """对指定 PDF 的 1-based 页码列表执行本地 OCR，返回 {页码: 文本}。"""
    if not page_numbers or not is_ocr_available():
        return {}
    binary = _ensure_ocr_binary()
    if binary is None:
        return {}

    pages_arg = ",".join(str(p) for p in page_numbers)
    timeout_sec = max(30, min(600, len(page_numbers) * 5))
    try:
        proc = subprocess.run(
            [str(binary), str(pdf_path), pages_arg],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("pdf_ocr execution failed: %s", exc)
        return {}

    if proc.returncode != 0:
        logger.warning("pdf_ocr returned %s: %s", proc.returncode, proc.stderr.strip())
        return {}

    try:
        parsed = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}
    return {int(k): str(v) for k, v in parsed.items() if str(v).strip()}


def ocr_image_bytes(data: bytes, suffix: str = ".png") -> str:
    """对独立图片字节流执行 macOS 原生 Vision OCR 识别（Spec 0020）。"""
    if not data or not is_ocr_available():
        return ""
    binary = _ensure_ocr_binary()
    if binary is None:
        return ""
    tmp_path: Path | None = None
    try:
        ext = suffix if suffix.startswith(".") else f".{suffix}"
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(data)
            tmp_path = Path(tf.name)
        proc = subprocess.run(
            [str(binary), "--image", str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            return ""
        parsed = json.loads(proc.stdout or "{}")
        return str(parsed.get("text") or "").strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("image ocr failed: %s", exc)
        return ""
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
