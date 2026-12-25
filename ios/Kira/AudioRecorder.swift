import AVFoundation
import Foundation

/// Records a question as 16 kHz mono 16-bit WAV. The bridge accepts this fast
/// path without ffmpeg, and whisper expects 16 kHz.
@MainActor
final class AudioRecorder: NSObject, ObservableObject {
    @Published var isRecording = false
    /// Latest microphone level, 0..1, for the listening orb. Polled by AppModel.
    private(set) var level: Double = 0

    private var recorder: AVAudioRecorder?
    private var fileURL: URL?
    private var meterTimer: Timer?

    func requestPermission() async -> Bool {
        await withCheckedContinuation { continuation in
            AVAudioSession.sharedInstance().requestRecordPermission { granted in
                continuation.resume(returning: granted)
            }
        }
    }

    func start() throws {
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(
            .playAndRecord,
            mode: .default,
            options: [.defaultToSpeaker, .allowBluetooth]
        )
        try session.setActive(true)

        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("kira-\(UUID().uuidString).wav")
        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatLinearPCM),
            AVSampleRateKey: 16000,
            AVNumberOfChannelsKey: 1,
            AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false,
            AVLinearPCMIsNonInterleaved: false
        ]
        let recorder = try AVAudioRecorder(url: url, settings: settings)
        recorder.isMeteringEnabled = true
        recorder.prepareToRecord()
        guard recorder.record() else {
            throw NSError(
                domain: "KiraAudio",
                code: 1,
                userInfo: [NSLocalizedDescriptionKey: "Could not start recording."]
            )
        }
        self.recorder = recorder
        self.fileURL = url
        self.isRecording = true
        self.level = 0
        startMetering()
    }

    /// Stops and returns the WAV bytes, or nil when nothing was recorded.
    func stop() -> Data? {
        stopMetering()
        recorder?.stop()
        recorder = nil
        isRecording = false
        guard let url = fileURL else { return nil }
        fileURL = nil
        defer { try? FileManager.default.removeItem(at: url) }
        return try? Data(contentsOf: url)
    }

    func cancel() {
        stopMetering()
        recorder?.stop()
        recorder = nil
        isRecording = false
        if let url = fileURL {
            try? FileManager.default.removeItem(at: url)
        }
        fileURL = nil
    }

    private func startMetering() {
        meterTimer?.invalidate()
        let timer = Timer(timeInterval: 0.05, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, let recorder = self.recorder else { return }
                recorder.updateMeters()
                let power = Double(recorder.averagePower(forChannel: 0))
                // -50 dB (quiet) .. 0 dB (loud), the same 0..1 range the panel orb takes.
                self.level = max(0, min(1, (power + 50) / 50))
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        meterTimer = timer
    }

    private func stopMetering() {
        meterTimer?.invalidate()
        meterTimer = nil
        level = 0
    }
}
