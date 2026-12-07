"""Chromium browsers on this machine: installed? running? Claude native host registered?

macOS is fully supported (profiles, tabs, focus, open). Linux and Windows: profiles,
extension sign-in and device mapping work; tab listing/focus is macOS-only.
"""
import os
import platform
import subprocess

from . import NATIVE_HOSTS

SYSTEM = platform.system()  # Darwin / Linux / Windows
HOME = os.path.expanduser("~")

# key, label, official?, {os: (app path or exe, data dir, process name)}, AppleScript name
_MAC = os.path.join(HOME, "Library", "Application Support")
_LIN = os.path.join(HOME, ".config")
_WIN = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))

BROWSERS = [
    ("chrome", "Chrome", True, {
        "Darwin": ("/Applications/Google Chrome.app", f"{_MAC}/Google/Chrome", "Google Chrome"),
        "Linux": ("google-chrome", f"{_LIN}/google-chrome", "chrome"),
        "Windows": ("chrome.exe", f"{_WIN}/Google/Chrome/User Data", "chrome.exe")}, "Google Chrome"),
    ("chrome-beta", "Chrome Beta", True, {
        "Darwin": ("/Applications/Google Chrome Beta.app", f"{_MAC}/Google/Chrome Beta", "Google Chrome Beta"),
        "Linux": ("google-chrome-beta", f"{_LIN}/google-chrome-beta", "chrome"),
        "Windows": ("chrome.exe", f"{_WIN}/Google/Chrome Beta/User Data", "chrome.exe")}, "Google Chrome Beta"),
    ("chrome-dev", "Chrome Dev", True, {
        "Darwin": ("/Applications/Google Chrome Dev.app", f"{_MAC}/Google/Chrome Dev", "Google Chrome Dev"),
        "Linux": ("google-chrome-unstable", f"{_LIN}/google-chrome-unstable", "chrome")}, "Google Chrome Dev"),
    ("chrome-canary", "Chrome Canary", True, {
        "Darwin": ("/Applications/Google Chrome Canary.app", f"{_MAC}/Google/Chrome Canary", "Google Chrome Canary"),
        "Windows": ("chrome.exe", f"{_WIN}/Google/Chrome SxS/User Data", "chrome.exe")}, "Google Chrome Canary"),
    ("edge", "Edge", True, {
        "Darwin": ("/Applications/Microsoft Edge.app", f"{_MAC}/Microsoft Edge", "Microsoft Edge"),
        "Linux": ("microsoft-edge", f"{_LIN}/microsoft-edge", "msedge"),
        "Windows": ("msedge.exe", f"{_WIN}/Microsoft/Edge/User Data", "msedge.exe")}, "Microsoft Edge"),
    ("edge-beta", "Edge Beta", True, {
        "Darwin": ("/Applications/Microsoft Edge Beta.app", f"{_MAC}/Microsoft Edge Beta", "Microsoft Edge Beta")},
     "Microsoft Edge Beta"),
    ("edge-dev", "Edge Dev", True, {
        "Darwin": ("/Applications/Microsoft Edge Dev.app", f"{_MAC}/Microsoft Edge Dev", "Microsoft Edge Dev")},
     "Microsoft Edge Dev"),
    ("brave", "Brave", False, {
        "Darwin": ("/Applications/Brave Browser.app", f"{_MAC}/BraveSoftware/Brave-Browser", "Brave Browser"),
        "Linux": ("brave-browser", f"{_LIN}/BraveSoftware/Brave-Browser", "brave"),
        "Windows": ("brave.exe", f"{_WIN}/BraveSoftware/Brave-Browser/User Data", "brave.exe")}, "Brave Browser"),
    ("arc", "Arc", False, {
        "Darwin": ("/Applications/Arc.app", f"{_MAC}/Arc/User Data", "Arc"),
        "Windows": ("Arc.exe", f"{_WIN}/Packages/TheBrowserCompany.Arc_ttt1ap7aakyb4/LocalCache/Local/Arc/User Data",
                    "Arc.exe")}, "Arc"),
    ("vivaldi", "Vivaldi", False, {
        "Darwin": ("/Applications/Vivaldi.app", f"{_MAC}/Vivaldi", "Vivaldi"),
        "Linux": ("vivaldi", f"{_LIN}/vivaldi", "vivaldi-bin"),
        "Windows": ("vivaldi.exe", f"{_WIN}/Vivaldi/User Data", "vivaldi.exe")}, "Vivaldi"),
    ("opera", "Opera", False, {
        "Darwin": ("/Applications/Opera.app", f"{_MAC}/com.operasoftware.Opera", "Opera")}, "Opera"),
    ("chromium", "Chromium", False, {
        "Darwin": ("/Applications/Chromium.app", f"{_MAC}/Chromium", "Chromium"),
        "Linux": ("chromium", f"{_LIN}/chromium", "chromium"),
        "Windows": ("chrome.exe", f"{_WIN}/Chromium/User Data", "chrome.exe")}, "Chromium"),
]


def _installed(app):
    if SYSTEM == "Darwin":
        return os.path.exists(app)
    from shutil import which
    return which(app) is not None


def _running(proc):
    try:
        if SYSTEM == "Windows":
            out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {proc}", "/NH"],
                                 capture_output=True, text=True, timeout=4).stdout
            return proc.lower() in out.lower()
        return subprocess.run(["pgrep", "-x", proc], capture_output=True, timeout=2).returncode == 0
    except Exception:
        return False


def _native_hosts(data_dir):
    if SYSTEM == "Windows":  # registered in the registry, not as files
        return {h: None for h in NATIVE_HOSTS}
    hosts = {}
    for h in NATIVE_HOSTS:
        try:
            hosts[h] = os.path.exists(os.path.join(data_dir, "NativeMessagingHosts", h + ".json"))
        except PermissionError:
            hosts[h] = None
    return hosts


def list_browsers(only_present=True):
    out = []
    for key, label, official, per_os, script in BROWSERS:
        if SYSTEM not in per_os:
            continue
        app, data, proc = per_os[SYSTEM]
        installed = _installed(app)
        if only_present and not installed and not os.path.isdir(data):
            continue
        hosts = _native_hosts(data)
        exe = (os.path.join(app, "Contents", "MacOS", os.path.basename(app)[:-4]) if SYSTEM == "Darwin" else app)
        out.append({
            "key": key, "label": label, "app": app, "exe": exe, "installed": installed,
            "dataDir": data, "process": proc, "scriptName": script,
            "running": _running(proc) if installed else False,
            "nativeHosts": hosts, "claudeCodeHost": hosts.get(NATIVE_HOSTS[0]),
            "official": official,
        })
    return out


def get(key):
    for b in list_browsers(only_present=False):
        if b["key"] == key:
            return b
    return None
