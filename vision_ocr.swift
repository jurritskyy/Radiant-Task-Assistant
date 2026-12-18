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
              let imageData = readExactly(Int(length)),
              let source = CGImageSourceCreateWithData(imageData as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            emit("{}")
            return true
        }

        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .fast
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
                guard let candidate = observation.topCandidates(1).first else { return nil }
                let box = observation.boundingBox
                return [
                    "text": candidate.string,
                    "confidence": candidate.confidence,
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
            emit("{}")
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
