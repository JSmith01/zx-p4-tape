// Encode example/video.py's frames and sound into a 1080p50 movie with macOS's
// own AVFoundation: H.264 at 20 Mbit/s, the picture scaled 4x with no
// smoothing and centred, the sound kept as 48 kHz 16-bit PCM in a .mov (as
// YouTube takes it). Also writes a PNG of one frame for a thumbnail.
//
//   swiftc -O example/encode_video.swift -o build/encode_video
//   build/encode_video build/video/p4 build/videos/p4-570.mov [thumbnail-second]
//
// The thumbnail is taken 10 s into the show unless a second is given.

import AVFoundation
import Compression
import CoreVideo
import Foundation
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
guard args.count >= 3 else {
    print("usage: encode_video FRAMES_DIR OUT.mov [thumbnail-second]")
    exit(2)
}
let dir = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])
let info = try JSONSerialization.jsonObject(with: Data(contentsOf: dir.appendingPathComponent("video.json"))) as! [String: Any]
let W = info["width"] as! Int, H = info["height"] as! Int
let fps = info["fps"] as! Int, count = info["frames"] as! Int
let showFrom = info["show_from_s"] as? Double
let thumbFrame = args.count > 3 ? Int(Double(args[3])! * Double(fps))
    : showFrom.map { min(count - 1, Int(($0 + 10) * Double(fps))) } ?? count / 2
let scale = 4, OW = 1920, OH = 1080
let ox = (OW - W * scale) / 2, oy = (OH - H * scale) / 2

// ZX Spectrum colours as BGRA words: normal at 0xD7, bright at 0xFF.
var palette = [UInt32](repeating: 0xFF00_0000, count: 16)
for i in 0..<16 {
    let v: UInt32 = i >= 8 ? 0xFF : 0xD7
    let b: UInt32 = i & 1 != 0 ? v : 0, r: UInt32 = i & 2 != 0 ? v : 0, g: UInt32 = i & 4 != 0 ? v : 0
    palette[i] = 0xFF00_0000 | r << 16 | g << 8 | b
}

let videoURL = outURL.deletingPathExtension().appendingPathExtension("video-only.mov")
try? FileManager.default.removeItem(at: videoURL)
try? FileManager.default.removeItem(at: outURL)

let writer = try AVAssetWriter(outputURL: videoURL, fileType: .mov)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264,
    AVVideoWidthKey: OW,
    AVVideoHeightKey: OH,
    AVVideoCompressionPropertiesKey: [
        AVVideoAverageBitRateKey: 20_000_000,
        AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
        AVVideoMaxKeyFrameIntervalKey: 2 * fps,
        AVVideoExpectedSourceFrameRateKey: fps,
    ],
])
input.expectsMediaDataInRealTime = false
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
    kCVPixelBufferWidthKey as String: OW,
    kCVPixelBufferHeightKey as String: OH,
])
writer.add(input)
guard writer.startWriting() else { fatalError("writer: \(String(describing: writer.error))") }
writer.startSession(atSourceTime: .zero)

func makeBuffer(_ pic: [UInt8]) -> CVPixelBuffer {
    var pb: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &pb)
    let buf = pb!
    CVPixelBufferLockBaseAddress(buf, [])
    let stride = CVPixelBufferGetBytesPerRow(buf) / 4
    let base = CVPixelBufferGetBaseAddress(buf)!.assumingMemoryBound(to: UInt32.self)
    var row = [UInt32](repeating: 0xFF00_0000, count: OW)
    for y in 0..<OH {
        (base + y * stride).update(repeating: 0xFF00_0000, count: OW)
    }
    for sy in 0..<H {
        for sx in 0..<W {
            let c = palette[Int(pic[sy * W + sx])]
            for k in 0..<scale { row[ox + sx * scale + k] = c }
        }
        for k in 0..<scale {
            row.withUnsafeBufferPointer { (base + (oy + sy * scale + k) * stride).update(from: $0.baseAddress!, count: OW) }
        }
    }
    CVPixelBufferUnlockBaseAddress(buf, [])
    return buf
}

func writePNG(_ buf: CVPixelBuffer, _ url: URL) {
    CVPixelBufferLockBaseAddress(buf, .readOnly)
    let ctx = CGContext(data: CVPixelBufferGetBaseAddress(buf), width: OW, height: OH, bitsPerComponent: 8,
                        bytesPerRow: CVPixelBufferGetBytesPerRow(buf), space: CGColorSpaceCreateDeviceRGB(),
                        bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
    let image = ctx.makeImage()!
    CVPixelBufferUnlockBaseAddress(buf, .readOnly)
    let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, image, nil)
    CGImageDestinationFinalize(dest)
}

let frames = try Data(contentsOf: dir.appendingPathComponent("frames.bin"))
var pos = 0
var current: CVPixelBuffer?
var pic = [UInt8](repeating: 0, count: W * H)
for i in 0..<count {
    let flag = frames[pos]
    pos += 1
    if flag == 1 {
        let n = Int(frames[pos]) | Int(frames[pos + 1]) << 8 | Int(frames[pos + 2]) << 16 | Int(frames[pos + 3]) << 24
        pos += 4
        let got = frames[pos..<pos + n].withUnsafeBytes { src in
            pic.withUnsafeMutableBytes { dst in
                compression_decode_buffer(dst.baseAddress!.assumingMemoryBound(to: UInt8.self), W * H,
                                          src.baseAddress!.assumingMemoryBound(to: UInt8.self), n, nil, COMPRESSION_ZLIB)
            }
        }
        precondition(got == W * H, "frame \(i): inflated \(got) bytes")
        pos += n
        current = makeBuffer(pic)
    }
    precondition(current != nil, "the first frame repeats nothing")
    if i == thumbFrame {
        writePNG(current!, outURL.deletingPathExtension().appendingPathExtension("png"))
    }
    while !input.isReadyForMoreMediaData { usleep(2000) }
    guard adaptor.append(current!, withPresentationTime: CMTime(value: Int64(i), timescale: Int32(fps))) else {
        fatalError("append \(i): \(String(describing: writer.error))")
    }
    if i % (10 * fps) == 0 { print("video \(i / fps) s") }
}
input.markAsFinished()
await writer.finishWriting()
guard writer.status == .completed else { fatalError("writer: \(String(describing: writer.error))") }

// Put the sound beside the picture, both as they are.
let comp = AVMutableComposition()
let vAsset = AVURLAsset(url: videoURL)
let aAsset = AVURLAsset(url: dir.appendingPathComponent("sound.wav"))
let vDur = try await vAsset.load(.duration)
let aDur = try await aAsset.load(.duration)
let vTrack = try await vAsset.loadTracks(withMediaType: .video).first!
let aTrack = try await aAsset.loadTracks(withMediaType: .audio).first!
try comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)!
    .insertTimeRange(CMTimeRange(start: .zero, duration: vDur), of: vTrack, at: .zero)
try comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)!
    .insertTimeRange(CMTimeRange(start: .zero, duration: CMTimeMinimum(vDur, aDur)), of: aTrack, at: .zero)
let export = AVAssetExportSession(asset: comp, presetName: AVAssetExportPresetPassthrough)!
export.outputURL = outURL
export.outputFileType = .mov
await export.export()
guard export.status == .completed else { fatalError("export: \(String(describing: export.error))") }
try? FileManager.default.removeItem(at: videoURL)
print("\(outURL.path): \(count) frames, \(String(format: "%.1f", vDur.seconds)) s")
