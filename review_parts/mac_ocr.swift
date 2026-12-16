import CoreGraphics
import Foundation
import ImageIO
import Vision

struct OCRItem: Codable {
    let text: String
    let confidence: Float
    let box: [Double] // [x, y, w, h] in top-left normalised coordinates (0..1)
}

struct OCROutput: Codable {
    let lines: [OCRItem]
    let error: String?
}

func printJSON(_ output: OCROutput) {
    let encoder = JSONEncoder()
    if let data = try? encoder.encode(output), let text = String(data: data, encoding: .utf8) {
        print(text)
    }
}

func loadCGImage(path: String, rotateDegrees: Int, cropRect: CGRect?) -> CGImage? {
    let url = URL(fileURLWithPath: path)
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }

    // Respect EXIF orientation automatically and downscale huge camera photos to 2200px
    // so Apple Vision finishes in under a second instead of stalling on 48MP images.
    let maxPixels = (cropRect != nil) ? 3200 : 2200
    let options: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: maxPixels,
    ]
    guard var cgImage = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
        ?? CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        return nil
    }

    let turns = ((rotateDegrees % 360) + 360) % 360
    if turns != 0 {
        let width = cgImage.width
        let height = cgImage.height
        let newWidth = (turns == 90 || turns == 270) ? height : width
        let newHeight = (turns == 90 || turns == 270) ? width : height
        guard let ctx = CGContext(
            data: nil,
            width: newWidth,
            height: newHeight,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return nil }

        ctx.translateBy(x: CGFloat(newWidth) / 2.0, y: CGFloat(newHeight) / 2.0)
        ctx.rotate(by: -CGFloat(turns) * .pi / 180.0)
        ctx.draw(cgImage, in: CGRect(x: -CGFloat(width) / 2.0, y: -CGFloat(height) / 2.0, width: CGFloat(width), height: CGFloat(height)))
        if let rotated = ctx.makeImage() {
            cgImage = rotated
        }
    }

    if let crop = cropRect {
        let w = CGFloat(cgImage.width)
        let h = CGFloat(cgImage.height)
        let pixelRect = CGRect(
            x: max(0, min(w - 1, crop.origin.x * w)),
            y: max(0, min(h - 1, crop.origin.y * h)),
            width: max(1, min(w, crop.size.width * w)),
            height: max(1, min(h, crop.size.height * h))
        ).integral
        if let cropped = cgImage.cropping(to: pixelRect) {
            cgImage = cropped
        }
    }

    return cgImage
}

let args = CommandLine.arguments
guard args.count >= 2 else {
    printJSON(OCROutput(lines: [], error: "usage: mac_ocr <image_path> [--rotate 0|90|180|270] [--crop x,y,w,h]"))
    exit(1)
}

let imagePath = args[1]
var rotateDegrees = 0
var cropRect: CGRect? = nil

var i = 2
while i < args.count {
    if args[i] == "--rotate", i + 1 < args.count {
        rotateDegrees = Int(args[i + 1]) ?? 0
        i += 2
    } else if args[i] == "--crop", i + 1 < args.count {
        let parts = args[i + 1].split(separator: ",").compactMap { Double($0) }
        if parts.count == 4 {
            cropRect = CGRect(x: parts[0], y: parts[1], width: parts[2], height: parts[3])
        }
        i += 2
    } else {
        i += 1
    }
}

guard let cgImage = loadCGImage(path: imagePath, rotateDegrees: rotateDegrees, cropRect: cropRect) else {
    printJSON(OCROutput(lines: [], error: "could not open image"))
    exit(1)
}

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
// Keep language correction off so part numbers like 93700-1P950 are not turned into English words.
request.usesLanguageCorrection = false
request.recognitionLanguages = ["en-US"]

let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
do {
    try handler.perform([request])
    let observations = request.results ?? []
    let items: [OCRItem] = observations.compactMap { obs in
        guard let top = obs.topCandidates(1).first else { return nil }
        let b = obs.boundingBox
        return OCRItem(
            text: top.string,
            confidence: top.confidence,
            box: [Double(b.origin.x), Double(1.0 - b.origin.y - b.size.height), Double(b.size.width), Double(b.size.height)]
        )
    }
    printJSON(OCROutput(lines: items, error: nil))
} catch {
    printJSON(OCROutput(lines: [], error: error.localizedDescription))
    exit(1)
}
