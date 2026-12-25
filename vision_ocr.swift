import AppKit
import Vision
import Foundation
import ImageIO
import Darwin

func emit(_ text: String) {
    FileHandle.standardOutput.write(Data((text + "\n").utf8))
}

func readExactly(_ count: Int) -> Data? {
    var result = Data()
    while result.count < count {
        let chunk = FileHandle.standardInput.readData(ofLength: count - result.count)
        if chunk.isEmpty { return nil }
        result.append(chunk)
    }
    return result
}

/// Build a grayscale image straight from 8-bit pixels, with no image decode.
/// The caller already holds the screenshot in memory, so shipping raw luma
/// avoids JPEG-encoding it in Python and decoding it here.
func makeGrayImage(_ pixels: Data, width: Int, height: Int) -> CGImage? {
    guard width > 0, height > 0,
          pixels.count >= width * height,
          let provider = CGDataProvider(data: pixels as CFData) else {
        return nil
    }
    return CGImage(
        width: width,
        height: height,
        bitsPerComponent: 8,
        bitsPerPixel: 8,
        bytesPerRow: width,
        space: CGColorSpaceCreateDeviceGray(),
        bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.none.rawValue),
        provider: provider,
        decode: nil,
        shouldInterpolate: false,
        intent: .defaultIntent
    )
}

/// Decode one request body into an image and its recognition quality.
///
/// The first byte selects the format: 1 for raw luma followed by 4-byte
/// big-endian width and height, 0 for a JPEG body. Anything else is treated as
/// a bare JPEG, which is the protocol older RTA builds send. Raw requests may
/// carry one trailing flags byte after the pixels (bit 0 = accurate model);
/// older helpers that read only width*height pixel bytes ignore it.
func decodeRequest(_ body: Data) -> (image: CGImage, accurate: Bool)? {
    guard let format = body.first else { return nil }
    if format == 1 {
        guard body.count > 9 else { return nil }
        let header = [UInt8](body.prefix(9))
        let width = Int(
            (UInt32(header[1]) << 24) | (UInt32(header[2]) << 16) |
            (UInt32(header[3]) << 8) | UInt32(header[4])
        )
        let height = Int(
            (UInt32(header[5]) << 24) | (UInt32(header[6]) << 16) |
            (UInt32(header[7]) << 8) | UInt32(header[8])
        )
        guard width > 0, height > 0, width * height <= 80_000_000 else {
            return nil
        }
        let pixelCount = width * height
        // A truncated body must be refused here, before subdata would trap
        // on a range past the end of the received bytes.
        guard body.count >= 9 + pixelCount else { return nil }
        let pixels = body.subdata(in: 9..<(9 + pixelCount))
        let flagIndex = body.startIndex + 9 + pixelCount
        let accurate = body.count > 9 + pixelCount
            && (body[flagIndex] & 1) != 0
        guard let image = makeGrayImage(pixels, width: width, height: height) else {
            return nil
        }
        return (image, accurate)
    }
    let jpeg = format == 0 ? body.subdata(in: 1..<body.count) : body
    guard let source = CGImageSourceCreateWithData(jpeg as CFData, nil) else {
        return nil
    }
    guard let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        return nil
    }
    return (image, false)
}

/// Physical footprint of this helper, including compressed pages. Used as a
/// safety valve in case a future macOS release starts retaining something
/// again; the autorelease pool below is the actual fix.
func physicalFootprint() -> UInt64 {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(
        MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size
    )
    let result = withUnsafeMutablePointer(to: &info) { pointer in
        pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { rebound in
            task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), rebound, &count)
        }
    }
    return result == KERN_SUCCESS ? info.phys_footprint : 0
}

func bigEndianBytes(_ value: Int) -> [UInt8] {
    let number = UInt32(truncatingIfNeeded: value)
    return [
        UInt8((number >> 24) & 0xff), UInt8((number >> 16) & 0xff),
        UInt8((number >> 8) & 0xff), UInt8(number & 0xff),
    ]
}

// `--probe` builds one image through the raw request path and exits, so tests
// can verify the protocol and image construction without OCR having to run.
if CommandLine.arguments.contains("--probe") {
    let width = 320
    let height = 200
    var body = Data([1])
    body.append(contentsOf: bigEndianBytes(width))
    body.append(contentsOf: bigEndianBytes(height))
    body.append(Data(repeating: 200, count: width * height))
    if let decoded = decodeRequest(body),
       decoded.image.width == width, decoded.image.height == height {
        emit("probe ok \(width)x\(height)")
        exit(0)
    }
    emit("probe failed")
    exit(1)
}

// This helper never returns to a run loop, so autoreleased objects would
// otherwise live until the process exits. That leaked roughly 0.7 MB per
// request in practice (19 GB of compressed memory after a 7-hour session).
let memoryLimit: UInt64 = 512 * 1024 * 1024
var requestCount: UInt64 = 0

while true {
    let keepGoing = autoreleasepool { () -> Bool in
        guard let header = readExactly(4) else { return false }
        let bytes = [UInt8](header)
        let length = (UInt32(bytes[0]) << 24) | (UInt32(bytes[1]) << 16) |
                     (UInt32(bytes[2]) << 8) | UInt32(bytes[3])
        guard length > 0, length < 80_000_000,
              let body = readExactly(Int(length)) else {
            emit("{}")
            return true
        }
        guard let decoded = decodeRequest(body) else {
            // Distinct from a recognition failure so the caller's logs can tell
            // a malformed request from a Vision error.
            emit("{\"error\": \"decode\"}")
            return true
        }
        let image = decoded.image

        let request = VNRecognizeTextRequest()
        // The fast model is the full-frame default; "accurate" is requested
        // for the smaller card crops where the fast model loses the small
        // italic reply labels and short task lines.
        request.recognitionLevel = decoded.accurate ? .accurate : .fast
        request.usesLanguageCorrection = true
        request.recognitionLanguages = ["en-US"]
        // Vision's default minimum is 1/32 of the image height (about 50 px
        // on a 1600 px Retina crop). The game's italic reply labels and short
        // task lines are smaller than that, so the default silently drops
        // them before the response matcher ever sees the text. Keep the floor
        // low enough for that UI text; the Python side still filters by
        // confidence and position.
        request.minimumTextHeight = 0.005
        // The Python caller supplies either the normal task-area crop or a cached
        // prompt crop. Process the entire supplied image so cached crops stay exact.
        request.regionOfInterest = CGRect(x: 0, y: 0, width: 1, height: 1)
        let handler = VNImageRequestHandler(cgImage: image, options: [:])

        do {
            try handler.perform([request])
            let rows: [[String: Any]] = (request.results ?? []).compactMap { observation in
                let candidates = observation.topCandidates(3)
                guard let candidate = candidates.first else { return nil }
                let box = observation.boundingBox
                // Runner-up readings are cheap to send and let the matchers
                // recover short italic labels whose top guess is garbled.
                let alternatives = candidates.dropFirst().map { $0.string }
                return [
                    "text": candidate.string,
                    "confidence": candidate.confidence,
                    "alternatives": alternatives,
                    "x": box.origin.x,
                    "y": 1 - box.origin.y - box.height,
                    "w": box.width,
                    "h": box.height,
                ]
            }
            let output = try JSONSerialization.data(withJSONObject: [
                "width": image.width,
                "height": image.height,
                "rows": rows,
            ])
            emit(String(data: output, encoding: .utf8)!)
        } catch {
            emit("{\"error\": \"vision\"}")
        }

        requestCount += 1
        if requestCount % 32 == 0 && physicalFootprint() > memoryLimit {
            // Exit cleanly so the Python app can restart a fresh helper instead
            // of letting the footprint grow without bound.
            exit(0)
        }
        return true
    }
    if !keepGoing { break }
}
