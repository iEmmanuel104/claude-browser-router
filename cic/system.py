"""Machine + Claude account facts. Fast: no network, no `claude` subprocess."""
import json
import os
import platform
import socket
import subprocess

from . import CLAUDE_JSON


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def claude_config():
    return _read_json(CLAUDE_JSON)


def account():
    """Current Claude login (whatever `claude auth login` last stored)."""
    o = claude_config().get("oauthAccount") or {}
    email = o.get("emailAddress")
    org = o.get("organizationUuid")
    return {
        "email": email,
        "name": o.get("displayName") or o.get("fullName"),
        "org": o.get("organizationName"),
        "orgId": org,
        "role": o.get("organizationRole"),
        "key": f"{email}|{org}" if email else None,
    }


def paired_device():
    ce = claude_config().get("chromeExtension") or {}
    return {"id": ce.get("pairedDeviceId"), "name": ce.get("pairedDeviceName")}


def _cmd(args, timeout=3):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def machine():
    return {
        "host": socket.gethostname(),
        "computerName": _cmd(["scutil", "--get", "ComputerName"]) or None,
        "os": f"macOS {platform.mac_ver()[0]}" if platform.system() == "Darwin" else platform.platform(),
        "arch": platform.machine(),
        "user": os.environ.get("USER"),
    }


def claude_code_version():
    for p in (os.path.expanduser("~/.local/bin/claude"), "claude"):
        v = _cmd([p, "--version"], timeout=5)
        if v:
            return v.split()[0]
    return None
