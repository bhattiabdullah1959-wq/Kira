import Combine
import Foundation
import SwiftUI

/// The KIRA orb: a particle sphere inside three tilted rings, with a waveform
/// that only appears while KIRA speaks. The geometry, colours, timings and
/// states are taken from the wall panel's orb (`kira-core/src/orb.ts`) so the
/// phone shows the same object, redrawn natively with SwiftUI Canvas.
enum OrbState: Equatable {
    case idle
    case wake
    case listening
    case thinking
    case speaking
    case alert
}

struct OrbStyle {
    let color: UInt32
    let ringSpeed: Double
    let pulse: Double
    let particle: Double
    let waveform: Double
    let spread: Double
}

extension OrbState {
    var style: OrbStyle {
        switch self {
        case .idle:
            return OrbStyle(color: 0x38F6FF, ringSpeed: 0.12, pulse: 0.06, particle: 1.0, waveform: 0, spread: 1.0)
        case .wake:
            return OrbStyle(color: 0x7DFBFF, ringSpeed: 0.55, pulse: 0.16, particle: 1.25, waveform: 0, spread: 1.18)
        case .listening:
            return OrbStyle(color: 0x38F6FF, ringSpeed: 0.25, pulse: 0.1, particle: 1.1, waveform: 0.18, spread: 1.04)
        case .thinking:
            return OrbStyle(color: 0x9A7DFF, ringSpeed: 1.5, pulse: 0.04, particle: 0.85, waveform: 0, spread: 0.94)
        case .speaking:
            return OrbStyle(color: 0x38F6FF, ringSpeed: 0.4, pulse: 0.08, particle: 1.15, waveform: 0.5, spread: 1.06)
        case .alert:
            return OrbStyle(color: 0xFF4752, ringSpeed: 0.9, pulse: 0.22, particle: 1.3, waveform: 0, spread: 1.1)
        }
    }
}

/// Holds the few values that carry from frame to frame (spin angles, wake
/// burst, eased colours and speeds). Kept apart from the view so SwiftUI never
/// resets the motion when it re-evaluates the body.
///
/// Everything that does not change from frame to frame — ring angles, the
/// tilted-ring trigonometry, the waveform's x and envelope — is computed once
/// here, so the Canvas loop only does projection and path building.
final class OrbEngine {
    private struct Dot {
        let x: Double
        let y: Double
        let z: Double
    }

    private struct Ring {
        let radius: Double
        let cosTiltX: Double
        let sinTiltX: Double
        let cosTiltY: Double
        let sinTiltY: Double
        let opacity: Double
    }

    private let dots: [Dot]
    private let rings: [Ring]
    private let ringCos: [Double]
    private let ringSin: [Double]
    private let waveX: [Double]
    private let waveEnvelope: [Double]
    private let wavePhaseA: [Double]
    private let wavePhaseB: [Double]

    private var groupY: Double = 0
    private var ringSpin: Double = 0
    private var ringTilt: Double = 0
    private var wakeBurst: Double = 0
    private var lastTime: TimeInterval?
    private var lastState: OrbState = .idle
    private var colorR: Double = 0.22
    private var colorG: Double = 0.96
    private var colorB: Double = 1.0
    private var ringSpeed: Double = 0.12
    private var pulse: Double = 0.06
    private var particleSize: Double = 1.0
    private var spread: Double = 1.0
    private var waveAmount: Double = 0
    private var waveOpacity: Double = 0

    init(particleCount: Int = 1400) {
        var state: UInt64 = 0x9E37_79B9_7F4A_7C15
        func random() -> Double {
            state &+= 0x9E37_79B9_7F4A_7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
            z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
            z = z ^ (z >> 31)
            return Double(z >> 11) / Double(UInt64(1) << 53)
        }

        // Build the dots as two interleaved Fibonacci spheres of half the
        // count each. Drawing every other dot (low power mode) then keeps an
        // even sphere of half the particles instead of an uneven spiral.
        let total = max(4, particleCount - particleCount % 2)
        let half = total / 2
        var layerA: [Dot] = []
        var layerB: [Dot] = []
        layerA.reserveCapacity(half)
        layerB.reserveCapacity(half)
        for layer in 0..<2 {
            for index in 0..<half {
                // Fibonacci sphere: even coverage, no clumping at the poles.
                let y = 1 - (Double(index) / Double(half - 1)) * 2
                let ring = (max(0, 1 - y * y)).squareRoot()
                let theta = Double(index) * 2.399963229728653
                let shell = 0.92 + random() * 0.11
                let dot = Dot(
                    x: cos(theta) * ring * shell,
                    y: y * shell,
                    z: sin(theta) * ring * shell
                )
                if layer == 0 {
                    layerA.append(dot)
                } else {
                    layerB.append(dot)
                }
            }
        }
        var built: [Dot] = []
        built.reserveCapacity(total)
        for index in 0..<half {
            built.append(layerA[index])
            built.append(layerB[index])
        }
        dots = built

        let specs: [(radius: Double, tiltX: Double, tiltY: Double, opacity: Double)] = [
            (1.32, 0.35, 0.6, 0.55),
            (1.52, 1.15, -0.35, 0.40),
            (1.75, -0.5, 1.25, 0.28),
        ]
        rings = specs.map { spec in
            Ring(
                radius: spec.radius,
                cosTiltX: cos(spec.tiltX),
                sinTiltX: sin(spec.tiltX),
                cosTiltY: cos(spec.tiltY),
                sinTiltY: sin(spec.tiltY),
                opacity: spec.opacity
            )
        }

        let ringSegments = 120
        var cosines: [Double] = []
        var sines: [Double] = []
        cosines.reserveCapacity(ringSegments + 1)
        sines.reserveCapacity(ringSegments + 1)
        for step in 0...ringSegments {
            let angle = (Double(step) / Double(ringSegments)) * 2 * Double.pi
            cosines.append(cos(angle))
            sines.append(sin(angle))
        }
        ringCos = cosines
        ringSin = sines

        let bars = 64
        var xs: [Double] = []
        var envelopes: [Double] = []
        var phaseA: [Double] = []
        var phaseB: [Double] = []
        for index in 0..<bars {
            let progress = Double(index) / Double(bars - 1)
            xs.append((progress - 0.5) * 3.1)
            envelopes.append(cos((progress - 0.5) * Double.pi))
            phaseA.append(Double(index) * 0.55)
            phaseB.append(Double(index) * 0.21)
        }
        waveX = xs
        waveEnvelope = envelopes
        wavePhaseA = phaseA
        wavePhaseB = phaseB
    }

    /// Draws one frame. `light` halves the particles, ring segments and
    /// waveform bars (Low Power Mode).
    func draw(
        in context: inout GraphicsContext,
        size: CGSize,
        state: OrbState,
        level: Double,
        time: TimeInterval,
        light: Bool
    ) {
        let width = Double(size.width)
        let height = Double(size.height)
        guard width > 1, height > 1 else { return }

        if lastTime == nil { lastTime = time }
        let delta = min(0.05, max(0, time - (lastTime ?? time)))
        lastTime = time

        let style = state.style
        if state == .wake && lastState != .wake { wakeBurst = 1 }
        lastState = state

        // Ease every visual parameter, so a state change is a colour and speed
        // shift rather than a jump.
        let ease = 1 - exp(-delta * 5.0)
        let targetR = Double((style.color >> 16) & 0xFF) / 255
        let targetG = Double((style.color >> 8) & 0xFF) / 255
        let targetB = Double(style.color & 0xFF) / 255
        colorR += (targetR - colorR) * ease
        colorG += (targetG - colorG) * ease
        colorB += (targetB - colorB) * ease
        ringSpeed += (style.ringSpeed - ringSpeed) * ease
        pulse += (style.pulse - pulse) * ease
        particleSize += (style.particle - particleSize) * ease
        spread += (style.spread - spread) * ease
        waveAmount += (style.waveform - waveAmount) * ease

        let waveTarget = state == .speaking ? 0.85 : state == .listening ? 0.35 : 0.0
        waveOpacity += (waveTarget - waveOpacity) * (1 - exp(-delta * 6.0))

        groupY += delta * ringSpeed * 0.35
        ringSpin += delta * ringSpeed
        ringTilt += delta * ringSpeed * 0.22
        wakeBurst = max(0, wakeBurst - delta * 0.9)

        // Same camera as the panel's three.js scene: 45 degree field of view at
        // z = 4.6, with the group scaled to fit the smaller side.
        let camZ = 4.6
        let ppm = min(width, height) * 0.2296
        let cx = width / 2
        let cy = height / 2
        let breathe = 1 + sin(time * (2 * Double.pi) / 4.2) * pulse
        let groupScale = breathe * (spread + wakeBurst * 0.22)
        let cosG = cos(groupY)
        let sinG = sin(groupY)
        let color = Color(.sRGB, red: colorR, green: colorG, blue: colorB, opacity: 1)
        let step = light ? 2 : 1

        context.blendMode = .plusLighter

        // Particles: one path per depth band, so the far side of the sphere
        // sits back and the near side reads bright.
        var near = Path()
        var middle = Path()
        var far = Path()
        var dotIndex = 0
        let dotCount = dots.count
        while dotIndex < dotCount {
            let dot = dots[dotIndex]
            dotIndex += step
            let x = (dot.x * cosG - dot.z * sinG) * groupScale
            let z = (dot.x * sinG + dot.z * cosG) * groupScale
            let y = dot.y * groupScale
            let factor = camZ / max(0.6, camZ - z)
            let px = cx + x * factor * ppm
            let py = cy - y * factor * ppm
            let radius = max(0.5, 0.0105 * particleSize * ppm * factor * 1.5)
            let diameter = radius * 2
            let rect = CGRect(
                x: CGFloat(px - radius),
                y: CGFloat(py - radius),
                width: CGFloat(diameter),
                height: CGFloat(diameter)
            )
            if factor > 1.12 {
                near.addEllipse(in: rect)
            } else if factor > 0.95 {
                middle.addEllipse(in: rect)
            } else {
                far.addEllipse(in: rect)
            }
        }
        context.fill(near, with: .color(color.opacity(0.95)))
        context.fill(middle, with: .color(color.opacity(0.62)))
        context.fill(far, with: .color(color.opacity(0.34)))

        // Three rings at different tilts, drawn as thin line art. Only the
        // spin and tilt angles change per frame; the ring's own tilt and its
        // unit circle were computed once in init.
        let cosSpin = cos(ringSpin)
        let sinSpin = sin(ringSpin)
        let cosSpinFast = cos(ringSpin * 1.35)
        let sinSpinFast = sin(ringSpin * 1.35)
        let cosTilt = cos(ringTilt)
        let sinTilt = sin(ringTilt)
        let lastRingStep = ringCos.count - 1
        for (index, ring) in rings.enumerated() {
            var path = Path()
            let even = index % 2 == 0
            let cSpin = even ? cosSpin : cosSpinFast
            let sSpin = even ? sinSpin : -sinSpinFast
            let cosY = ring.cosTiltY * cosTilt - ring.sinTiltY * sinTilt
            let sinY = ring.sinTiltY * cosTilt + ring.cosTiltY * sinTilt
            let cosX = ring.cosTiltX
            let sinX = ring.sinTiltX
            var ringStep = 0
            while ringStep <= lastRingStep {
                let rx = ringCos[ringStep] * ring.radius
                let ry = ringSin[ringStep] * ring.radius
                // Spin around Z, then tilt around X, then yaw around Y.
                let x1 = rx * cSpin - ry * sSpin
                let y1 = rx * sSpin + ry * cSpin
                let y2 = y1 * cosX
                let z2 = y1 * sinX
                let x3 = x1 * cosY + z2 * sinY
                let z3 = -x1 * sinY + z2 * cosY
                let gx = (x3 * cosG - z3 * sinG) * groupScale
                let gz = (x3 * sinG + z3 * cosG) * groupScale
                let gy = y2 * groupScale
                let factor = camZ / max(0.6, camZ - gz)
                let point = CGPoint(
                    x: CGFloat(cx + gx * factor * ppm),
                    y: CGFloat(cy - gy * factor * ppm)
                )
                if ringStep == 0 {
                    path.move(to: point)
                } else {
                    path.addLine(to: point)
                }
                ringStep += step
            }
            context.stroke(
                path,
                with: .color(color.opacity(ring.opacity)),
                style: StrokeStyle(lineWidth: 1.15, lineCap: .round, lineJoin: .round)
            )
        }

        // Waveform: 64 points that only rise while speaking or listening.
        if waveOpacity > 0.01 {
            let amplitude: Double
            if state == .listening && level > 0.01 {
                amplitude = max(0, min(1, level))
            } else {
                amplitude = 0.35 + sin(time * 2.2) * 0.12
            }
            let t9 = time * 9
            let t55 = time * 5.5
            let count = waveX.count
            var path = Path()
            var index = 0
            while index < count {
                let wobble =
                    sin(wavePhaseA[index] + t9) * 0.5 +
                    sin(wavePhaseB[index] - t55) * 0.5
                let y = wobble * waveEnvelope[index] * amplitude * waveAmount * 1.6
                let x = waveX[index]
                let z = 0.35
                let gx = (x * cosG - z * sinG) * groupScale
                let gz = (x * sinG + z * cosG) * groupScale
                let gy = y * groupScale
                let factor = camZ / max(0.6, camZ - gz)
                let point = CGPoint(
                    x: CGFloat(cx + gx * factor * ppm),
                    y: CGFloat(cy - gy * factor * ppm)
                )
                if index == 0 {
                    path.move(to: point)
                } else {
                    path.addLine(to: point)
                }
                index += step
            }
            context.stroke(
                path,
                with: .color(color.opacity(waveOpacity)),
                style: StrokeStyle(lineWidth: 1.6, lineCap: .round, lineJoin: .round)
            )
        }
        context.blendMode = .normal
    }
}

/// Live orb view.
///
/// Normal playback is 30 fps. In iPhone Low Power Mode it drops to 20 fps
/// with half the particles, half the ring segments and half the waveform
/// bars. Reduce Motion holds one still frame, and the timeline pauses while
/// the app is in the background. The soft glow is a static SwiftUI background
/// layer, so the Canvas loop does not repaint it every frame.
struct KiraOrbView: View {
    let state: OrbState
    var level: Double = 0

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var lowPowerMode = ProcessInfo.processInfo.isLowPowerModeEnabled
    @State private var engine: OrbEngine

    init(state: OrbState, level: Double = 0, particleCount: Int = 1400) {
        self.state = state
        self.level = level
        self._engine = State(initialValue: OrbEngine(particleCount: particleCount))
    }

    private var paused: Bool {
        reduceMotion || scenePhase != .active
    }

    private var frameInterval: Double {
        lowPowerMode ? 1.0 / 20.0 : 1.0 / 30.0
    }

    private var glowColor: Color {
        Color(hex: state.style.color)
    }

    var body: some View {
        TimelineView(.animation(minimumInterval: frameInterval, paused: paused)) { timeline in
            Canvas { context, size in
                engine.draw(
                    in: &context,
                    size: size,
                    state: state,
                    level: level,
                    time: timeline.date.timeIntervalSinceReferenceDate,
                    light: lowPowerMode
                )
            }
        }
        // A new schedule takes effect when the view identity changes with the
        // power state; the engine keeps the motion continuous.
        .id(lowPowerMode)
        .background {
            GeometryReader { geometry in
                RadialGradient(
                    colors: [
                        glowColor.opacity(0.20),
                        glowColor.opacity(0.05),
                        glowColor.opacity(0),
                    ],
                    center: .center,
                    startRadius: 0,
                    endRadius: min(geometry.size.width, geometry.size.height) * 0.44
                )
            }
            .animation(.easeInOut(duration: 0.5), value: state)
        }
        .onReceive(NotificationCenter.default.publisher(for: .NSProcessInfoPowerStateDidChange)) { _ in
            lowPowerMode = ProcessInfo.processInfo.isLowPowerModeEnabled
        }
        .accessibilityHidden(true)
    }
}
