import Foundation
import SwiftUI

/// The KIRA orb: a particle sphere inside three tilted rings, with a waveform
/// that only appears while KIRA speaks. The geometry, colours, timings and
/// states are taken from the wall panel's orb (`kira-core/src/orb.ts`) so the
/// phone shows the same object, redrawn natively with SwiftUI Canvas.
enum OrbState {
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
final class OrbEngine {
    private struct Dot {
        let x: Double
        let y: Double
        let z: Double
    }

    private struct Ring {
        let radius: Double
        let tiltX: Double
        let tiltY: Double
        let opacity: Double
    }

    private let dots: [Dot]
    private let rings: [Ring] = [
        Ring(radius: 1.32, tiltX: 0.35, tiltY: 0.6, opacity: 0.55),
        Ring(radius: 1.52, tiltX: 1.15, tiltY: -0.35, opacity: 0.40),
        Ring(radius: 1.75, tiltX: -0.5, tiltY: 1.25, opacity: 0.28),
    ]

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

        let total = max(2, particleCount)
        var built: [Dot] = []
        built.reserveCapacity(total)
        for index in 0..<total {
            // Fibonacci sphere: even coverage, no clumping at the poles.
            let y = 1 - (Double(index) / Double(total - 1)) * 2
            let ring = (max(0, 1 - y * y)).squareRoot()
            let theta = Double(index) * 2.399963229728653
            let shell = 0.92 + random() * 0.11
            built.append(Dot(
                x: cos(theta) * ring * shell,
                y: y * shell,
                z: sin(theta) * ring * shell
            ))
        }
        dots = built
    }

    func draw(
        in context: inout GraphicsContext,
        size: CGSize,
        state: OrbState,
        level: Double,
        time: TimeInterval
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

        // Soft light behind the sphere.
        let glowRadius = CGFloat(min(width, height) * 0.44)
        let glowRect = CGRect(
            x: CGFloat(cx) - glowRadius,
            y: CGFloat(cy) - glowRadius,
            width: glowRadius * 2,
            height: glowRadius * 2
        )
        context.fill(
            Path(ellipseIn: glowRect),
            with: .radialGradient(
                Gradient(colors: [color.opacity(0.20), color.opacity(0.05), color.opacity(0)]),
                center: CGPoint(x: cx, y: cy),
                startRadius: 0,
                endRadius: glowRadius
            )
        )

        context.blendMode = .plusLighter

        // Particles: one path per depth band, so the far side of the sphere
        // sits back and the near side reads bright.
        var near = Path()
        var middle = Path()
        var far = Path()
        for dot in dots {
            let x = (dot.x * cosG - dot.z * sinG) * groupScale
            let z = (dot.x * sinG + dot.z * cosG) * groupScale
            let y = dot.y * groupScale
            let factor = camZ / max(0.6, camZ - z)
            let px = cx + x * factor * ppm
            let py = cy - y * factor * ppm
            let radius = max(0.5, 0.0105 * particleSize * ppm * factor * 1.5)
            let rect = CGRect(
                x: CGFloat(px - radius),
                y: CGFloat(py - radius),
                width: CGFloat(radius * 2),
                height: CGFloat(radius * 2)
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

        // Three rings at different tilts, drawn as thin line art.
        let segments = 120
        for (index, ring) in rings.enumerated() {
            var path = Path()
            let spin = index % 2 == 0 ? ringSpin : -ringSpin * 1.35
            let yaw = ring.tiltY + ringTilt
            let cosSpin = cos(spin)
            let sinSpin = sin(spin)
            let cosX = cos(ring.tiltX)
            let sinX = sin(ring.tiltX)
            let cosY = cos(yaw)
            let sinY = sin(yaw)
            for step in 0...segments {
                let angle = (Double(step) / Double(segments)) * 2 * Double.pi
                let rx = cos(angle) * ring.radius
                let ry = sin(angle) * ring.radius
                // Spin around Z, then tilt around X, then yaw around Y.
                let x1 = rx * cosSpin - ry * sinSpin
                let y1 = rx * sinSpin + ry * cosSpin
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
                if step == 0 {
                    path.move(to: point)
                } else {
                    path.addLine(to: point)
                }
            }
            context.stroke(
                path,
                with: .color(color.opacity(ring.opacity)),
                style: StrokeStyle(lineWidth: 1.15, lineCap: .round, lineJoin: .round)
            )
        }

        // Waveform: 64 points that only rise while speaking or listening.
        if waveOpacity > 0.01 {
            let bars = 64
            let amplitude: Double
            if state == .listening && level > 0.01 {
                amplitude = max(0, min(1, level))
            } else {
                amplitude = 0.35 + sin(time * 2.2) * 0.12
            }
            var path = Path()
            for index in 0..<bars {
                let progress = Double(index) / Double(bars - 1)
                let x = (progress - 0.5) * 3.1
                let envelope = cos((progress - 0.5) * Double.pi)
                let wobble =
                    sin(Double(index) * 0.55 + time * 9) * 0.5 +
                    sin(Double(index) * 0.21 - time * 5.5) * 0.5
                let y = wobble * envelope * amplitude * waveAmount * 1.6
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

/// Live orb view. Run it at 30 fps; `reduceMotion` holds one still frame.
struct KiraOrbView: View {
    let state: OrbState
    var level: Double = 0

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var engine: OrbEngine

    init(state: OrbState, level: Double = 0, particleCount: Int = 1400) {
        self.state = state
        self.level = level
        self._engine = State(initialValue: OrbEngine(particleCount: particleCount))
    }

    var body: some View {
        TimelineView(.animation(
            minimumInterval: reduceMotion ? 10.0 : 1.0 / 30.0,
            paused: reduceMotion
        )) { timeline in
            Canvas { context, size in
                engine.draw(
                    in: &context,
                    size: size,
                    state: state,
                    level: level,
                    time: timeline.date.timeIntervalSinceReferenceDate
                )
            }
        }
        .accessibilityHidden(true)
    }
}
