import CoreImage
import CoreMedia
import Foundation
import ScreenCaptureKit

let columns = 32, rows = 20
func machNow() -> Double { var info = mach_timebase_info_data_t(); mach_timebase_info(&info); return Double(mach_absolute_time()) * Double(info.numer) / Double(info.denom) / 1e6 }
func machMs(_ ticks: UInt64) -> Double { var info = mach_timebase_info_data_t(); mach_timebase_info(&info); return Double(ticks) * Double(info.numer) / Double(info.denom) / 1e6 }
let offset = Date().timeIntervalSince1970 * 1000 - machNow()

final class Watcher: NSObject, SCStreamOutput, SCStreamDelegate {
  var last: [UInt8] = []
  let shots = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : nil
  let context = CIContext()
  func stream(_ stream: SCStream, didStopWithError error: Error) { print("{\"stopped\":\"\(error.localizedDescription)\"}"); exit(2) }
  func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
    guard type == .screen, let info = (CMSampleBufferGetSampleAttachmentsArray(buffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first,
      let raw = info[.status] as? Int, raw == SCFrameStatus.complete.rawValue, let pixels = CMSampleBufferGetImageBuffer(buffer) else { return }
    let shown = (info[.displayTime] as? UInt64).map(machMs) ?? machNow()
    CVPixelBufferLockBaseAddress(pixels, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(pixels, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(pixels)?.assumingMemoryBound(to: UInt8.self) else { return }
    let w = CVPixelBufferGetWidth(pixels), h = CVPixelBufferGetHeight(pixels), stride = CVPixelBufferGetBytesPerRow(pixels)
    var grid = [UInt8]()
    for r in 0..<rows { for c in 0..<columns {
      var sum = [0, 0, 0], n = 0
      for y in Swift.stride(from: r * h / rows, to: (r + 1) * h / rows, by: 2) { for x in Swift.stride(from: c * w / columns, to: (c + 1) * w / columns, by: 2) {
        let p = base + y * stride + x * 4; sum[0] += Int(p[2]); sum[1] += Int(p[1]); sum[2] += Int(p[0]); n += 1
      } }
      grid += sum.map { UInt8($0 / max(n, 1)) }
    } }
    var changed = 0
    if last.count == grid.count { for i in Swift.stride(from: 0, to: grid.count, by: 3) where (0..<3).contains(where: { abs(Int(grid[i + $0]) - Int(last[i + $0])) > 1 }) { changed += 1 } } else { changed = -1 }
    last = grid
    if changed != 0, let shots, let space = CGColorSpace(name: CGColorSpace.sRGB) { try? context.writeJPEGRepresentation(of: CIImage(cvPixelBuffer: pixels), to: URL(fileURLWithPath: "\(shots)/\(Int(shown + offset)).jpg"), colorSpace: space, options: [:]) }
    if changed != 0 { print("{\"t\":\(((shown + offset) * 10).rounded() / 10),\"n\":\(changed),\"g\":\"\(Data(grid).base64EncodedString())\"}"); fflush(stdout) }
  }
}
let watcher = Watcher()
var stream: SCStream?
Task {
  do {
    let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
    let display = content.displays[0], config = SCStreamConfiguration()
    config.width = 640; config.height = 640 * display.height / display.width; config.minimumFrameInterval = CMTime(value: 1, timescale: 60); config.queueDepth = 8; config.pixelFormat = kCVPixelFormatType_32BGRA; config.colorSpaceName = CGColorSpace.sRGB; config.showsCursor = false
    let made = SCStream(filter: SCContentFilter(display: display, excludingWindows: []), configuration: config, delegate: watcher)
    try made.addStreamOutput(watcher, type: .screen, sampleHandlerQueue: DispatchQueue(label: "frames", qos: .userInteractive))
    try await made.startCapture(); stream = made
    print("{\"ready\":true}"); fflush(stdout)
  } catch { print("{\"stopped\":\"\(error.localizedDescription)\"}"); exit(1) }
}
dispatchMain()
