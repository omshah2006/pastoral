// Draws Pastoral's app icon: rolling hills at dawn, with a footpath that forks as it climbs (hypotheses
// branching off what's known). Usage: swift scripts/icon.swift OUT.png   (1024×1024, macOS icon grid)
import AppKit

let size: CGFloat = 1024
let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "icon.png"

func rgb(_ hex: UInt32, _ a: CGFloat = 1) -> CGColor {
    CGColor(srgbRed: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255,
            blue: CGFloat(hex & 0xff) / 255, alpha: a)
}

let space = CGColorSpace(name: CGColorSpace.sRGB)!
let ctx = CGContext(data: nil, width: Int(size), height: Int(size), bitsPerComponent: 8, bytesPerRow: 0,
                    space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
// Work top-down like a design tool: y grows downward.
ctx.translateBy(x: 0, y: size)
ctx.scaleBy(x: 1, y: -1)

// The squircle body on Apple's 1024 grid: 824 wide, centred, a little higher than the middle for the shadow.
let body = CGRect(x: 100, y: 92, width: 824, height: 824)
let shape = CGPath(roundedRect: body, cornerWidth: 185, cornerHeight: 185, transform: nil)

ctx.saveGState()
ctx.setShadow(offset: CGSize(width: 0, height: 14), blur: 28, color: rgb(0x000000, 0.28))
ctx.addPath(shape)
ctx.setFillColor(rgb(0xF4E7CC))
ctx.fillPath()
ctx.restoreGState()

ctx.saveGState()
ctx.addPath(shape)
ctx.clip()

func linear(_ colors: [CGColor], _ locations: [CGFloat], from a: CGPoint, to b: CGPoint) {
    let g = CGGradient(colorsSpace: space, colors: colors as CFArray, locations: locations)!
    ctx.drawLinearGradient(g, start: a, end: b, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
}

// Dawn sky: warm cream at the horizon, a pale blue-grey above.
linear([rgb(0xC9D6D9), rgb(0xF1E4C8), rgb(0xF7D9A8)], [0, 0.55, 1],
       from: CGPoint(x: 0, y: body.minY), to: CGPoint(x: 0, y: 560))

// The sun, low and soft, with a halo.
let sun = CGPoint(x: 668, y: 372)
let halo = CGGradient(colorsSpace: space, colors: [rgb(0xFFF3D6, 0.9), rgb(0xFFF3D6, 0)] as CFArray,
                      locations: [0, 1])!
ctx.drawRadialGradient(halo, startCenter: sun, startRadius: 40, endCenter: sun, endRadius: 230, options: [])
ctx.setFillColor(rgb(0xFFF6E2))
ctx.fillEllipse(in: CGRect(x: sun.x - 74, y: sun.y - 74, width: 148, height: 148))

// A hill: a smooth ridge through the given points, filled down to the bottom edge with a vertical gradient.
func hill(_ ridge: [CGPoint], top: CGColor, bottom: CGColor) {
    let p = CGMutablePath()
    p.move(to: CGPoint(x: body.minX - 20, y: body.maxY + 20))
    p.addLine(to: ridge[0])
    for i in 1..<ridge.count {
        let a = ridge[i - 1], b = ridge[i]
        let mid = (a.x + b.x) / 2
        p.addCurve(to: b, control1: CGPoint(x: mid, y: a.y), control2: CGPoint(x: mid, y: b.y))
    }
    p.addLine(to: CGPoint(x: body.maxX + 20, y: body.maxY + 20))
    p.closeSubpath()
    ctx.saveGState()
    ctx.addPath(p)
    ctx.clip()
    let minY = ridge.map(\.y).min()!
    linear([top, bottom], [0, 1], from: CGPoint(x: 0, y: minY), to: CGPoint(x: 0, y: body.maxY))
    ctx.restoreGState()
}

hill([CGPoint(x: 60, y: 520), CGPoint(x: 330, y: 430), CGPoint(x: 640, y: 505), CGPoint(x: 964, y: 440)],
     top: rgb(0xB7C9A0), bottom: rgb(0x9DB487))
hill([CGPoint(x: 60, y: 610), CGPoint(x: 420, y: 545), CGPoint(x: 760, y: 600), CGPoint(x: 964, y: 560)],
     top: rgb(0x8DAE74), bottom: rgb(0x6F9459))
hill([CGPoint(x: 60, y: 720), CGPoint(x: 300, y: 650), CGPoint(x: 640, y: 700), CGPoint(x: 964, y: 640)],
     top: rgb(0x55824D), bottom: rgb(0x2F5A38))

// The footpath: a cubic Bézier drawn as a run of discs that shrink with distance, so it narrows as it climbs,
// then forks into two lanes on the far hills.
func bezier(_ p0: CGPoint, _ c1: CGPoint, _ c2: CGPoint, _ p1: CGPoint, _ t: CGFloat) -> CGPoint {
    let u = 1 - t
    return CGPoint(x: u*u*u*p0.x + 3*u*u*t*c1.x + 3*u*t*t*c2.x + t*t*t*p1.x,
                   y: u*u*u*p0.y + 3*u*u*t*c1.y + 3*u*t*t*c2.y + t*t*t*p1.y)
}

func tapered(_ p0: CGPoint, _ c1: CGPoint, _ c2: CGPoint, _ p1: CGPoint, from r0: CGFloat, to r1: CGFloat,
             color: CGColor) {
    ctx.setFillColor(color)
    for i in 0...400 {
        let t = CGFloat(i) / 400
        let c = bezier(p0, c1, c2, p1, t)
        let r = r0 + (r1 - r0) * t
        ctx.fillEllipse(in: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
    }
}

let fork = CGPoint(x: 512, y: 612)
let leftEnd = CGPoint(x: 360, y: 500), rightEnd = CGPoint(x: 700, y: 520)
let trunk = (CGPoint(x: 430, y: 940), CGPoint(x: 610, y: 820), CGPoint(x: 420, y: 700), fork)
let left = (fork, CGPoint(x: 470, y: 575), CGPoint(x: 410, y: 530), leftEnd)
let right = (fork, CGPoint(x: 590, y: 600), CGPoint(x: 650, y: 545), rightEnd)
let pathColor = rgb(0xF6E9CB)
let edge = rgb(0x1F3F28, 0.22)  // a soft edge so the path sits in the grass
tapered(trunk.0, trunk.1, trunk.2, trunk.3, from: 24, to: 12, color: edge)
tapered(trunk.0, trunk.1, trunk.2, trunk.3, from: 19, to: 9, color: pathColor)
for lane in [left, right] {
    tapered(lane.0, lane.1, lane.2, lane.3, from: 8, to: 5, color: pathColor)
}

// Waypoints: where the path forks, and where each lane reaches the ridge.
func dot(_ c: CGPoint, _ r: CGFloat) {
    ctx.setFillColor(rgb(0x2F5A38))
    ctx.fillEllipse(in: CGRect(x: c.x - r - 6, y: c.y - r - 6, width: 2 * r + 12, height: 2 * r + 12))
    ctx.setFillColor(rgb(0xFFF6E2))
    ctx.fillEllipse(in: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
}
dot(fork, 17)
dot(leftEnd, 12)
dot(rightEnd, 12)

// A faint top highlight, like light on glass.
linear([rgb(0xFFFFFF, 0.18), rgb(0xFFFFFF, 0)], [0, 1],
       from: CGPoint(x: 0, y: body.minY), to: CGPoint(x: 0, y: body.minY + 260))
ctx.restoreGState()

let image = ctx.makeImage()!
let rep = NSBitmapImageRep(cgImage: image)
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
print("Wrote \(out)")
