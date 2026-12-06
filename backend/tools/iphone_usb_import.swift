import Foundation
import ImageCaptureCore

/// Minimal macOS ImageCaptureCore CLI helper for listing & importing photos from a USB-connected iPhone.
/// Usage:
///   iphone_usb_import list
///   iphone_usb_import import <dest_dir> [limit] [device_name]

final class USBPhotoHelper: NSObject, ICDeviceBrowserDelegate, ICCameraDeviceDelegate, ICCameraDeviceDownloadDelegate {
    let mode: String
    let destDir: String?
    let limit: Int
    let targetDeviceName: String?

    let browser = ICDeviceBrowser()
    var discoveredCameras: [ICCameraDevice] = []
    var activeCamera: ICCameraDevice?
    var pendingDownloads = 0
    var downloadedFiles: [String] = []
    var finished = false

    init(mode: String, destDir: String?, limit: Int, targetDeviceName: String?) {
        self.mode = mode
        self.destDir = destDir
        self.limit = limit
        self.targetDeviceName = targetDeviceName
        super.init()
    }

    func start() {
        browser.delegate = self
        let mask = ICDeviceTypeMask(rawValue: ICDeviceTypeMask.camera.rawValue)!
        let locMask = ICDeviceLocationTypeMask(rawValue: ICDeviceLocationTypeMask.local.rawValue)!
        browser.browsedDeviceTypeMask = ICDeviceTypeMask(rawValue: mask.rawValue | locMask.rawValue)!
        browser.start()

        let timeoutSec: Double = (mode == "list") ? 3.0 : 120.0
        DispatchQueue.main.asyncAfter(deadline: .now() + timeoutSec) {
            if !self.finished {
                if self.mode == "list" {
                    self.emitDeviceListAndExit()
                } else {
                    self.finishImport()
                }
            }
        }
        RunLoop.main.run()
    }

    func deviceBrowser(_ browser: ICDeviceBrowser, didAdd device: ICDevice, moreComing: Bool) {
        if let camera = device as? ICCameraDevice {
            discoveredCameras.append(camera)
            if mode == "import" && activeCamera == nil {
                if targetDeviceName == nil || camera.name == targetDeviceName {
                    activeCamera = camera
                    camera.delegate = self
                    camera.requestOpenSession()
                }
            }
        }
        if mode == "list" && !moreComing {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
                self.emitDeviceListAndExit()
            }
        }
    }

    func deviceBrowser(_ browser: ICDeviceBrowser, didRemove device: ICDevice, moreGoing: Bool) {}

    func device(_ device: ICDevice, didOpenSessionWithError error: Error?) {
        if let error = error {
            fputs("Failed to open device session: \(error.localizedDescription)\n", stderr)
            exit(1)
        }
    }

    func device(_ device: ICDevice, didCloseSessionWithError error: Error?) {}
    func didRemove(_ device: ICDevice) {}

    func cameraDevice(_ camera: ICCameraDevice, didAdd items: [ICCameraItem]) {}
    func cameraDevice(_ camera: ICCameraDevice, didRemove items: [ICCameraItem]) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceiveThumbnail thumbnail: CGImage?, for item: ICCameraItem, error: Error?) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceiveMetadata metadata: [AnyHashable : Any]?, for item: ICCameraItem, error: Error?) {}
    func cameraDevice(_ camera: ICCameraDevice, didRenameItems items: [ICCameraItem]) {}
    func cameraDeviceDidChangeCapability(_ camera: ICCameraDevice) {}
    func cameraDevice(_ camera: ICCameraDevice, didReceivePTPEvent eventData: Data) {}
    func cameraDeviceDidRemoveAccessRestriction(_ device: ICDevice) {}
    func cameraDeviceDidEnableAccessRestriction(_ device: ICDevice) {}
    func deviceDidBecomeReady(withCompleteContentCatalog device: ICCameraDevice) {
        let camera = device
        guard let destDir = destDir else {
            finishImport()
            return
        }
        let allowedExts = Set(["jpg", "jpeg", "png", "heic", "heif", "webp"])
        let files = (camera.mediaFiles ?? []).compactMap { $0 as? ICCameraFile }.filter { file in
            let ext = (file.name as NSString?)?.pathExtension.lowercased() ?? ""
            return allowedExts.contains(ext)
        }
        // Take the most recent `limit` photos
        let sorted = files.sorted { ($0.creationDate ?? .distantPast) > ($1.creationDate ?? .distantPast) }
        let selected = Array(sorted.prefix(limit))
        if selected.isEmpty {
            finishImport()
            return
        }

        pendingDownloads = selected.count
        let destURL = URL(fileURLWithPath: destDir)
        for file in selected {
            let options: [ICDownloadOption: Any] = [
                .downloadsDirectoryURL: destURL,
                .overwrite: true
            ]
            camera.requestDownloadFile(file, options: options, downloadDelegate: self, didDownloadSelector: #selector(didDownloadFile(_:error:options:contextInfo:)), contextInfo: nil)
        }
    }

    @objc func didDownloadFile(_ file: ICCameraFile, error: Error?, options: [String: Any], contextInfo: UnsafeMutableRawPointer?) {
        if error == nil, let saved = options["ICSavedFilename"] as? String {
            downloadedFiles.append(saved)
        }
        pendingDownloads -= 1
        if pendingDownloads <= 0 {
            finishImport()
        }
    }

    func emitDeviceListAndExit() {
        finished = true
        let payload = discoveredCameras.map { cam in
            [
                "name": cam.name ?? "USB Camera",
                "uuid": cam.uuidString ?? "",
                "transport": cam.transportType ?? "USB"
            ]
        }
        if let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
           let str = String(data: data, encoding: .utf8) {
            print(str)
        } else {
            print("[]")
        }
        exit(0)
    }

    func finishImport() {
        finished = true
        activeCamera?.requestCloseSession()
        print("Downloaded \(downloadedFiles.count) photo(s)")
        exit(0)
    }
}

let args = CommandLine.arguments
let mode = args.count > 1 ? args[1] : "list"
let destDir = args.count > 2 ? args[2] : nil
let limit = args.count > 3 ? (Int(args[3]) ?? 80) : 80
let deviceName = args.count > 4 ? args[4] : nil

let helper = USBPhotoHelper(mode: mode, destDir: destDir, limit: limit, targetDeviceName: deviceName)
helper.start()
