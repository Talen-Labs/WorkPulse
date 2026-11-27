import AppKit
import ApplicationServices
import CoreServices
import ScreenCaptureKit
import Vision
import CryptoKit

let fm = FileManager.default
let home = fm.homeDirectoryForCurrentUser
let root = URL(
    fileURLWithPath: ProcessInfo.processInfo.environment["WORKPULSE_HOME"]
        ?? home.appendingPathComponent(".workpulse").path
)
let iso = ISO8601DateFormatter()
let outputLock = NSLock()
var outputHandle = FileHandle.standardOutput

func emit(_ type: String, _ payload: [String: Any] = [:]) {
    var row = payload
    row["type"] = type
    row["captured_at"] = iso.string(from: Date())
    outputLock.lock()
    defer { outputLock.unlock() }
    if let data = try? JSONSerialization.data(withJSONObject: row),
       var line = String(data: data, encoding: .utf8) {
        line += "\n"
        outputHandle.write(Data(line.utf8))
    }
}

func attr(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, key as CFString, &value) == .success else { return nil }
    return value
}

func readWindow(_ pid: pid_t) -> (String, String, Bool) {
    let app = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app, 0.15)
    guard let ref = attr(app, kAXFocusedWindowAttribute),
          CFGetTypeID(ref) == AXUIElementGetTypeID() else {
        return ("", "", false)
    }
    let window = unsafeBitCast(ref, to: AXUIElement.self)
    let title = attr(window, kAXTitleAttribute) as? String ?? ""
    if let focused = attr(app, kAXFocusedUIElementAttribute),
       CFGetTypeID(focused) == AXUIElementGetTypeID(),
       attr(unsafeBitCast(focused, to: AXUIElement.self), kAXSubroleAttribute) as? String == "AXSecureTextField" {
        return (title, "", true)
    }
    var queue = [window]
    var seen = Set<String>()
    var texts = [String]()
    var nodes = 0
    var length = 0
    let deadline = Date().addingTimeInterval(0.35)
    while !queue.isEmpty && nodes < 150 && length < 8000 && Date() < deadline {
        let e = queue.removeFirst()
        nodes += 1
        if attr(e, kAXSubroleAttribute) as? String == "AXSecureTextField" { continue }
        let role = attr(e, kAXRoleAttribute) as? String ?? ""
        if ["AXStaticText", "AXHeading", "AXLink"].contains(role) {
            for key in [kAXValueAttribute, kAXTitleAttribute] {
                if let text = attr(e, key) as? String, !text.isEmpty, !seen.contains(text) {
                    let part = String(text.prefix(2000))
                    texts.append(part)
                    seen.insert(text)
                    length += part.count
                }
            }
        }
        if let children = attr(e, kAXChildrenAttribute) as? [AXUIElement] {
            queue.append(contentsOf: children.prefix(50))
        }
    }
    return (title, texts.joined(separator: "\n"), false)
}

var stream: FSEventStreamRef?
let fsCallback: FSEventStreamCallback = { _, _, count, pathsPointer, flags, ids in
    let paths = unsafeBitCast(pathsPointer, to: NSArray.self) as! [String]
    for i in 0..<count {
        let path = paths[i]
        let bits = flags[i]
        if bits & UInt32(kFSEventStreamEventFlagMustScanSubDirs | kFSEventStreamEventFlagUserDropped | kFSEventStreamEventFlagKernelDropped) != 0 {
            emit("filesystem_gap", ["path": path, "flags": bits])
            continue
        }
        emit("file_change", ["path": path, "flags": bits, "fs_event_id": ids[i]])
    }
}

struct RuntimePolicy {
    var ocrEnabled: Bool = true
    var ocrInterval: TimeInterval = 45
    var workHoursEnabled: Bool = false
    var workHoursStart: String = "09:00"
    var workHoursEnd: String = "19:00"
    var excludedApps: Set<String> = [
        "com.apple.systempreferences",
        "com.apple.keychainaccess",
        "com.apple.loginwindow",
        "com.1password.1password",
        "com.agilebits.onepassword7",
        "com.bitwarden.desktop",
        "io.workpulse.agent"
    ]
}

func loadPolicy() -> RuntimePolicy {
    var pol = RuntimePolicy()
    let file = root.appendingPathComponent("policy.json")
    guard let data = try? Data(contentsOf: file),
          let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
        return pol
    }
    if let v = json["screenshot_ocr_enabled"] as? Bool { pol.ocrEnabled = v }
    if let v = json["screenshot_interval_seconds"] as? Double { pol.ocrInterval = max(15, v) }
    if let v = json["work_hours_enabled"] as? Bool { pol.workHoursEnabled = v }
    if let v = json["work_hours_start"] as? String { pol.workHoursStart = v }
    if let v = json["work_hours_end"] as? String { pol.workHoursEnd = v }
    if let arr = json["exclude_apps"] as? [String] {
        for item in arr { pol.excludedApps.insert(item) }
    }
    return pol
}

func withinWorkHours(_ pol: RuntimePolicy) -> Bool {
    if !pol.workHoursEnabled { return true }
    let f = DateFormatter()
    f.dateFormat = "HH:mm"
    f.timeZone = TimeZone(identifier: "Asia/Shanghai")
    let now = f.string(from: Date())
    if pol.workHoursStart <= pol.workHoursEnd {
        return now >= pol.workHoursStart && now <= pol.workHoursEnd
    }
    return now >= pol.workHoursStart || now <= pol.workHoursEnd
}

final class Sensor {
    var previous = ""
    var textHash = ""
    var lastHeartbeat = Date.distantPast
    var lastCapture = Date.distantPast
    var imageHash = ""
    var capturing = false
    var lastTextRead = Date.distantPast
    var lastText = ""
    var lastSecure = false
    var suspended = false
    var observers = [NSObjectProtocol]()

    init() {
        let cfg = root.appendingPathComponent("config.json")
        let config = (try? Data(contentsOf: cfg)).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
        let paths = config["watch_roots"] as? [String] ?? []
        if !paths.isEmpty {
            var context = FSEventStreamContext(version: 0, info: nil, retain: nil, release: nil, copyDescription: nil)
            stream = FSEventStreamCreate(
                nil,
                fsCallback,
                &context,
                paths as CFArray,
                FSEventStreamEventId(kFSEventStreamEventIdSinceNow),
                3,
                UInt32(kFSEventStreamCreateFlagUseCFTypes | kFSEventStreamCreateFlagFileEvents)
            )
            if let stream = stream {
                FSEventStreamSetDispatchQueue(stream, DispatchQueue.main)
                emit("filesystem_watch", ["started": FSEventStreamStart(stream), "roots": paths])
            }
        }
        let nc = NSWorkspace.shared.notificationCenter
        observers.append(nc.addObserver(forName: NSWorkspace.willSleepNotification, object: nil, queue: .main) { [weak self] _ in
            self?.suspended = true; emit("sleep")
        })
        observers.append(nc.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            self?.suspended = false; emit("wake")
        })
        let dnc = DistributedNotificationCenter.default()
        observers.append(dnc.addObserver(forName: NSNotification.Name("com.apple.screenIsLocked"), object: nil, queue: .main) { [weak self] _ in
            self?.suspended = true; emit("locked")
        })
        observers.append(dnc.addObserver(forName: NSNotification.Name("com.apple.screenIsUnlocked"), object: nil, queue: .main) { [weak self] _ in
            self?.suspended = false; emit("unlocked")
        })
    }

    func tick() {
        let paused = fm.fileExists(atPath: root.appendingPathComponent("PAUSED").path)
        let pol = loadPolicy()
        let inHours = withinWorkHours(pol)
        let ax = AXIsProcessTrusted()
        let screen = CGPreflightScreenCaptureAccess()

        if Date().timeIntervalSince(lastHeartbeat) >= 20 {
            emit("sensor_health", [
                "accessibility": ax,
                "screen_recording": screen,
                "paused": paused,
                "suspended": suspended,
                "outside_work_hours": !inHours
            ])
            lastHeartbeat = Date()
        }

        guard !paused && !suspended && inHours, let app = NSWorkspace.shared.frontmostApplication else { return }
        let bundle = app.bundleIdentifier ?? "unknown"
        let appName = app.localizedName ?? bundle
        if pol.excludedApps.contains(bundle) || pol.excludedApps.contains(appName) {
            if previous != "excluded" {
                emit("excluded_app", ["app": "隐私应用（已自动跳过）"])
                previous = "excluded"
            }
            return
        }

        let switched = !previous.hasPrefix("\(app.processIdentifier):")
        var title = ""
        var text = ""
        var secure = false
        if ax && (switched || Date().timeIntervalSince(lastTextRead) >= 15) {
            (title, text, secure) = readWindow(app.processIdentifier)
            lastTextRead = Date()
            lastText = text
            lastSecure = secure
        } else if ax {
            let element = AXUIElementCreateApplication(app.processIdentifier)
            AXUIElementSetMessagingTimeout(element, 0.1)
            if let focused = attr(element, kAXFocusedWindowAttribute), CFGetTypeID(focused) == AXUIElementGetTypeID() {
                title = attr(unsafeBitCast(focused, to: AXUIElement.self), kAXTitleAttribute) as? String ?? ""
            }
            text = lastText
            secure = lastSecure
        }

        let key = "\(app.processIdentifier):\(title)"
        if key != previous {
            emit("activity", ["app": appName, "bundle_id": bundle, "pid": app.processIdentifier, "window_title": title])
            previous = key
            lastText = ""
        }
        let hash = SHA256.hash(data: Data(text.utf8)).description
        if !text.isEmpty && hash != textHash && !secure {
            emit("visible_text", ["app": appName, "bundle_id": bundle, "window_title": title, "text": text, "method": "accessibility_static_text"])
            textHash = hash
        }

        let idle = [CGEventType.mouseMoved, .keyDown, .leftMouseDown, .scrollWheel].map {
            CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: $0)
        }.min() ?? 999
        guard pol.ocrEnabled && screen && !secure && idle < 180 && !capturing && Date().timeIntervalSince(lastCapture) >= pol.ocrInterval else { return }
        lastCapture = Date()
        capturing = true
        Task { await capture(app: appName, bundle: bundle, pid: app.processIdentifier, title: title) }
    }

    func capture(app: String, bundle: String, pid: pid_t, title: String) async {
        defer { capturing = false }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
            guard let window = content.windows.filter({
                $0.owningApplication?.processID == pid && $0.windowLayer == 0 && $0.frame.width > 200 && $0.frame.height > 100
            }).max(by: { $0.frame.width * $0.frame.height < $1.frame.width * $1.frame.height }) else { return }

            let filter = SCContentFilter(desktopIndependentWindow: window)
            let cfg = SCStreamConfiguration()
            let scale = min(1, 1500 / max(window.frame.width, window.frame.height))
            cfg.width = max(1, Int(window.frame.width * scale))
            cfg.height = max(1, Int(window.frame.height * scale))
            cfg.showsCursor = false
            let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
            let bitmap = NSBitmapImageRep(cgImage: image)
            guard let jpg = bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.68]) else { return }
            let hash = SHA256.hash(data: jpg).description
            guard hash != imageHash else { return }
            imageHash = hash

            let df = DateFormatter()
            df.timeZone = TimeZone(identifier: "Asia/Shanghai")
            df.dateFormat = "yyyy-MM-dd"
            let day = df.string(from: Date())
            let dir = root.appendingPathComponent("local_screenshots/\(day)")
            try fm.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let dest = dir.appendingPathComponent("\(Int(Date().timeIntervalSince1970 * 1000)).jpg")
            try jpg.write(to: dest, options: .atomic)

            var result: [String: Any] = [
                "app": app,
                "bundle_id": bundle,
                "window_title": title,
                "screenshot": dest.path,
                "bytes": jpg.count,
                "method": "screen_capture_ocr",
                "text": ""
            ]
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .accurate
            request.recognitionLanguages = ["zh-Hans", "en-US"]
            request.usesLanguageCorrection = false
            do {
                try VNImageRequestHandler(cgImage: image).perform([request])
                result["text"] = request.results?.compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n") ?? ""
            } catch {
                result["ocr_error"] = error.localizedDescription
            }
            emit("screen", result)
        } catch {
            emit("capture_error", ["error": error.localizedDescription, "app": app])
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var item: NSStatusItem!
    var worker: Process?
    var timer: Timer?
    var sensor: Sensor?
    var sensorTimer: Timer?
    var pipe: Pipe?
    var terminationSignal: DispatchSourceSignal?

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGTERM, SIG_IGN)
        terminationSignal = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        terminationSignal?.setEventHandler { NSApp.terminate(nil) }
        terminationSignal?.resume()

        try? fm.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "脉"
        refreshMenu()
        timer = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { [weak self] _ in self?.refreshMenu() }

        let runtime = root.appendingPathComponent("runtime.json")
        let config = (try? Data(contentsOf: runtime)).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: String] } ?? [:]
        let child = Process()
        child.executableURL = URL(fileURLWithPath: config["python"] ?? "/usr/bin/python3")
        child.arguments = ["-m", "agent.cli", "run", "--sensor", "embedded"]
        let channel = Pipe()
        child.standardInput = channel
        pipe = channel
        var env = ProcessInfo.processInfo.environment
        env["WORKPULSE_HOME"] = root.path
        env["PYTHONUNBUFFERED"] = "1"
        if let repoRoot = config["repo_root"] {
            env["PYTHONPATH"] = repoRoot
        }
        child.environment = env
        child.terminationHandler = { _ in DispatchQueue.main.async { NSApp.terminate(nil) } }
        do {
            try child.run()
            worker = child
            outputHandle = channel.fileHandleForWriting
            sensor = Sensor()
            sensor?.tick()
            sensorTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.sensor?.tick() }
        } catch {
            NSLog("WorkPulse worker failed: %@", error.localizedDescription)
            NSApp.terminate(nil)
        }
    }

    func refreshMenu() {
        let menu = NSMenu()
        let isPaused = fm.fileExists(atPath: root.appendingPathComponent("PAUSED").path)
        let pol = loadPolicy()
        let inHours = withinWorkHours(pol)
        for (title, action) in [
            ("打开今日记录", #selector(openToday)),
            ("查看并确认今日日报", #selector(openReview)),
            ("查看运行状态", #selector(showStatus)),
            (isPaused ? "继续采集" : "暂停采集", #selector(togglePause)),
            ("授权窗口文字读取…", #selector(accessibility)),
            ("授权屏幕录制权限…", #selector(screenPermission)),
        ] {
            let entry = NSMenuItem(title: title, action: action, keyEquivalent: "")
            entry.target = self
            menu.addItem(entry)
        }
        item.menu = menu
        item.button?.title = isPaused ? "脉·暂停" : (!inHours ? "脉·停采" : "脉")
    }

    @objc func openToday() { NSWorkspace.shared.open(root.appendingPathComponent("today.md")) }

    @objc func openReview() {
        let cfgPath = root.appendingPathComponent("config.json")
        if let data = try? Data(contentsOf: cfgPath),
           let cfg = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let urlStr = cfg["review_url"] as? String,
           let url = URL(string: urlStr) {
            NSWorkspace.shared.open(url)
        }
    }

    @objc func showStatus() {
        let status = (try? String(contentsOf: root.appendingPathComponent("状态说明.txt"), encoding: .utf8)) ?? "WorkPulse 启动中"
        let alert = NSAlert()
        alert.messageText = "WorkPulse 团队日报助手"
        alert.informativeText = status
        alert.runModal()
    }

    @objc func togglePause() {
        let p = root.appendingPathComponent("PAUSED")
        if fm.fileExists(atPath: p.path) { try? fm.removeItem(at: p) }
        else { fm.createFile(atPath: p.path, contents: Data()) }
        refreshMenu()
    }

    @objc func accessibility() {
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
    }

    @objc func screenPermission() {
        _ = CGRequestScreenCaptureAccess()
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture")!)
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let process = worker, process.isRunning {
            process.terminate()
            process.waitUntilExit()
        }
    }
}

umask(0o077)
if CommandLine.arguments.contains("--sensor") {
    let sensor = Sensor()
    sensor.tick()
    let timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { _ in sensor.tick() }
    RunLoop.main.add(timer, forMode: .common)
    RunLoop.main.run()
} else {
    let application = NSApplication.shared
    application.setActivationPolicy(.accessory)
    let delegate = AppDelegate()
    application.delegate = delegate
    application.run()
}
