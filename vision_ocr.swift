import AppKit
import Vision
import Foundation
import ImageIO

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

while let header = readExactly(4) {
    let bytes = [UInt8](header)
    let length = (UInt32(bytes[0]) << 24) | (UInt32(bytes[1]) << 16) |
                 (UInt32(bytes[2]) << 8) | UInt32(bytes[3])
    guard length > 0, length < 80_000_000,
          let imageData = readExactly(Int(length)),
          let source = CGImageSourceCreateWithData(imageData as CFData, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        emit("{}")
        continue
    }

    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .fast
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["en-US"]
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
}
