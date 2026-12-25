import SwiftUI

/// KIRA's colours, taken from the wall panel's one theme file
/// (`kira-core/src/theme/tokens.css`) so the phone app and the panel look like
/// one product instead of two unrelated tools.
enum KiraTheme {
    static let void = Color(hex: 0x04070D)
    static let panel = Color(hex: 0x09121B)
    static let chip = Color(hex: 0x0B1520)
    static let ink = Color(hex: 0xE2F4FF)
    static let dim = Color(hex: 0x94ACBE)
    static let ghost = Color(hex: 0x4F677A)
    static let core = Color(hex: 0x38F6FF)
    static let edge = Color(hex: 0x287A91)
    static let alert = Color(hex: 0xFF4752)
    static let warn = Color(hex: 0xFFBE5C)
    static let good = Color(hex: 0x54FFB2)
    static let hairline = Color.white.opacity(0.08)
    static let hairlineStrong = Color.white.opacity(0.14)
}

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        let red = Double((hex >> 16) & 0xFF) / 255
        let green = Double((hex >> 8) & 0xFF) / 255
        let blue = Double(hex & 0xFF) / 255
        self.init(.sRGB, red: red, green: green, blue: blue, opacity: opacity)
    }
}

/// The page background: near-black blue with one soft cyan light from the top,
/// the same void and glow the wall panel sits on.
struct KiraBackdrop: View {
    var body: some View {
        ZStack {
            KiraTheme.void
            RadialGradient(
                colors: [KiraTheme.core.opacity(0.10), KiraTheme.void.opacity(0)],
                center: .top,
                startRadius: 0,
                endRadius: 460
            )
            RadialGradient(
                colors: [Color(hex: 0x1B3A52).opacity(0.32), KiraTheme.void.opacity(0)],
                center: .bottomTrailing,
                startRadius: 0,
                endRadius: 380
            )
        }
        .ignoresSafeArea()
    }
}

/// The wordmark: tracked, heavy and rounded, so the name carries the brand
/// without needing a custom font file in the bundle.
struct KiraWordmark: View {
    var size: CGFloat = 20

    var body: some View {
        Text("KIRA")
            .font(.system(size: size, weight: .heavy, design: .rounded))
            .kerning(size * 0.22)
            .foregroundStyle(KiraTheme.ink)
            .accessibilityLabel("KIRA")
    }
}

/// A small static orb glyph for message rows and labels. It uses the same
/// ring-and-core shape as the live orb without starting a second animation.
struct OrbMark: View {
    var size: CGFloat = 24
    var color: Color = KiraTheme.core

    var body: some View {
        Canvas { context, canvas in
            let width = canvas.width
            let height = canvas.height
            let center = CGPoint(x: width / 2, y: height / 2)
            let radius = min(width, height) / 2

            // Two tilted rings.
            var outer = Path()
            outer.addEllipse(in: CGRect(
                x: center.x - radius * 0.95,
                y: center.y - radius * 0.40,
                width: radius * 1.90,
                height: radius * 0.80
            ))
            context.stroke(
                outer,
                with: .color(color.opacity(0.55)),
                style: StrokeStyle(lineWidth: max(1, radius * 0.075), lineCap: .round)
            )

            var inner = Path()
            inner.addEllipse(in: CGRect(
                x: center.x - radius * 0.55,
                y: center.y - radius * 0.55,
                width: radius * 1.10,
                height: radius * 1.10
            ))
            context.stroke(
                inner,
                with: .color(color.opacity(0.35)),
                style: StrokeStyle(lineWidth: max(1, radius * 0.07), lineCap: .round)
            )

            // Bright core with a soft falloff.
            let coreRect = CGRect(
                x: center.x - radius * 0.40,
                y: center.y - radius * 0.40,
                width: radius * 0.80,
                height: radius * 0.80
            )
            context.fill(
                Path(ellipseIn: coreRect),
                with: .radialGradient(
                    Gradient(colors: [Color.white.opacity(0.95), color.opacity(0.85), color.opacity(0)]),
                    center: center,
                    startRadius: 0,
                    endRadius: radius * 0.40
                )
            )
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
