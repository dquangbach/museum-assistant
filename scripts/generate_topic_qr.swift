// Run from the repository root on macOS: swift scripts/generate_topic_qr.swift
// Uses the system QR encoder and independently decodes each image with Vision.
import Foundation
import CoreImage
import AppKit
import Vision

struct Topic: Decodable {
    let id: String
    let title: String
    let catalog_number: Int
}
func escaped(_ text: String) -> String {
    text.replacingOccurrences(of: "&", with: "&amp;")
        .replacingOccurrences(of: "<", with: "&lt;")
        .replacingOccurrences(of: ">", with: "&gt;")
        .replacingOccurrences(of: "\"", with: "&quot;")
}
let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let topics = try JSONDecoder().decode([Topic].self,
    from: Data(contentsOf: root.appendingPathComponent("Dataset/metadata/topics.json")))
    .sorted { $0.catalog_number < $1.catalog_number }
precondition(!topics.isEmpty && Set(topics.map(\.id)).count == topics.count, "Topic IDs must be unique")
let destination = root.appendingPathComponent("docs/qr-samples/topics", isDirectory: true)
try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
let context = CIContext()
var manifest: [[String: String]] = []
var cards: [String] = []
var rows: [String] = []
for topic in topics {
    precondition(topic.id.range(of: "^TOPIC[0-9]+$", options: .regularExpression) != nil, "Invalid topic ID")
    let payload = "museum://topic/\(topic.id)"
    let encoder = CIFilter(name: "CIQRCodeGenerator")!
    encoder.setValue(Data(payload.utf8), forKey: "inputMessage")
    encoder.setValue("M", forKey: "inputCorrectionLevel")
    let matrix = encoder.outputImage!
    let padded = matrix.extent.insetBy(dx: -4, dy: -4)
    let white = CIImage(color: CIColor(red: 1, green: 1, blue: 1)).cropped(to: padded)
    let image = matrix.composited(over: white).transformed(by: CGAffineTransform(scaleX: 12, y: 12))
    let cgImage = context.createCGImage(image, from: image.extent)!
    let bitmap = NSBitmapImageRep(cgImage: cgImage)
    let png = bitmap.representation(using: .png, properties: [:])!
    let filename = "\(topic.id).png"
    let file = destination.appendingPathComponent(filename)
    try png.write(to: file, options: .atomic)
    // Validate the actual exported PNG, not just the in-memory payload.
    let request = VNDetectBarcodesRequest()
    request.symbologies = [.qr]
    try VNImageRequestHandler(url: file).perform([request])
    precondition(request.results?.contains(where: { $0.payloadStringValue == payload }) == true,
                 "QR verification failed for \(topic.id)")
    manifest.append(["topic_id": topic.id, "title": topic.title, "payload": payload, "file": filename])
    cards.append("<article><h2>\(escaped(topic.title))</h2><a href=\"\(filename)\"><img src=\"\(filename)\" alt=\"QR \(topic.id)\"></a><p>\(topic.id)</p><code>\(payload)</code></article>")
    rows.append("| \(topic.id) | \(topic.title.replacingOccurrences(of: "|", with: "\\|")) | [PNG](\(filename)) |")
}
let json = try JSONSerialization.data(withJSONObject: manifest, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
try json.write(to: destination.appendingPathComponent("manifest.json"))
let html = """
<!doctype html>
<html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>QR cho \(topics.count) chủ đề — Museo Danang</title>
<style>
*{box-sizing:border-box}body{font:16px system-ui,sans-serif;margin:24px;color:#171717;background:#faf8f5}header{max-width:1000px;margin:0 auto 24px}h1{font-size:28px}main{max-width:1200px;margin:auto;display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:20px}article{background:white;border:1px solid #ddd;border-radius:12px;padding:18px;text-align:center;break-inside:avoid}h2{font-size:17px;min-height:42px;margin:0}img{width:100%;max-width:300px;image-rendering:pixelated}p{font-weight:bold;margin:4px}code{font-size:12px;overflow-wrap:anywhere}@media print{body{background:white;margin:0}header p{display:none}main{grid-template-columns:repeat(3,1fr);gap:10mm}article{border:1px solid #aaa;padding:3mm;border-radius:0}h2{font-size:11pt}code{font-size:8pt}img{max-width:48mm}}@page{size:A4;margin:12mm}
</style>
<header><h1>QR cho \(topics.count) chủ đề — Museo Danang</h1><p>Mở Quét QR trong ứng dụng để quét. Điện thoại cần kết nối được backend. Nhấn ảnh để xem riêng hoặc dùng chức năng In của trình duyệt.</p></header>
<main>\(cards.joined(separator: "\n"))</main></html>
"""
try html.write(to: destination.appendingPathComponent("index.html"), atomically: true, encoding: .utf8)
let readme = """
# QR các chủ đề Museo Danang

Được tạo từ `Dataset/metadata/topics.json`. Mỗi PNG chứa `museum://topic/TOPICxxx`, có viền trắng và không phụ thuộc IP hoặc tên miền backend.

Mở [trang xem/in QR](index.html) bằng trình duyệt để xem toàn bộ và in. Quét trong ứng dụng Museo Danang; camera mặc định của điện thoại có thể không mở ứng dụng vì chưa đăng ký deep link. App cần kết nối được backend và topic phải đã được import.

Tạo lại trên macOS từ thư mục gốc project bằng `swift scripts/generate_topic_qr.swift`. Script dùng Core Image để tạo PNG, sau đó dùng Vision đọc lại từng file để xác minh nội dung. Không cài thêm thư viện hoặc sửa Dataset/database. [Manifest](manifest.json) ghi ID, tên và payload của từng mã.

| Topic | Tên chủ đề | Ảnh QR |
| --- | --- | --- |
\(rows.joined(separator: "\n"))

"""
try readme.write(to: destination.appendingPathComponent("README.md"), atomically: true, encoding: .utf8)
print("Generated and decoded \(topics.count)/\(topics.count) topic QR images: docs/qr-samples/topics/")
