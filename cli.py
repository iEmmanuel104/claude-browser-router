#!/usr/bin/env python3
"""cic: Claude-in-Chrome browser router CLI."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from cic import devices as dev  # noqa: E402
from cic import report, router, state as st, system  # noqa: E402
from cic.profiles import all_profiles, find  # noqa: E402
from cic.tabs import automation_browsers, focus, list_tabs  # noqa: E402
from cic import actions, changes  # noqa: E402


def _mcp_tab_map(s):
    m = {}
    for did, v in s.get("mcpTabs", {}).items():
        for t in v.get("tabIds", []):
            m[int(t)] = did
    return m


def cmd_status(a):
    s, info = report.build(with_version=True)
    st.save(s)
    if a.json:
        print(json.dumps(info, indent=2, default=str))
    else:
        print(report.text(info, verbose=not a.short))


def cmd_profiles(a):
    profiles, blocked = all_profiles()
    if a.json:
        print(json.dumps({"profiles": profiles, "blocked": blocked}, indent=2))
        return
    if blocked:
        print("!", report.FDA_FIX)
    for i, p in enumerate(profiles, 1):
        print(f"{i:>2}. {p['display']:<50} [{p['dir']}]{'  ext' if p['hasExtension'] else ''}")


def cmd_use(a):
    if getattr(a, "device", None):
        s = st.load()
        hits = [d for d in s["devices"] if d.startswith(a.device)]
        if len(hits) != 1:
            sys.exit(f"device '{a.device}' matches {len(hits)} devices")
        pref = router.set_pref_device(s, hits[0], dev.device_label(s, hits[0]))
        router.route(s, apply_pairing=True)
        st.save(s)
        print(f"{system.account()['email']} → {pref['display']} (device {hits[0]})")
        return
    profiles, blocked = all_profiles()
    if blocked and not profiles:
        sys.exit("! " + report.FDA_FIX)
    cands = [p for p in profiles if p["hasExtension"]] or profiles
    if a.profile:
        if a.profile.isdigit() and 0 < int(a.profile) <= len(cands):
            hits = [cands[int(a.profile) - 1]]
        else:
            hits = find(a.profile, profiles)
        if len(hits) != 1:
            print(f"{'No' if not hits else 'Several'} profiles match '{a.profile}':")
            for p in hits or cands:
                print("  ", p["display"], f"[{p['dir']}]")
            sys.exit(1)
        chosen = hits[0]
    else:
        if not sys.stdin.isatty():  # never prompt when driven by MCP / a pipe
            sys.exit("Say which profile: cic use \"<profile name, email or dir>\" (or --device <id>).")
        for i, p in enumerate(cands, 1):
            print(f"{i:>2}. {p['display']}  [{p['dir']}]")
        pick = input("Use which profile for Claude in Chrome? ").strip()
        if not pick.isdigit() or not 0 < int(pick) <= len(cands):
            sys.exit("cancelled")
        chosen = cands[int(pick) - 1]
    if not chosen["hasExtension"]:
        print(f"note: Claude in Chrome isn't installed in {chosen['display']}; install it there and click Connect.")
    s = st.load()
    report.refresh_mapping(s, profiles)
    pref = router.set_pref(s, chosen)
    r = router.route(s, apply_pairing=True)
    st.save(s)
    print(f"{system.account()['email']} → {pref['display']}")
    if r.get("deviceId"):
        print(f"device {r['deviceId']} {'(paired now)' if r['changed'] else '(already paired)'}"
              f"{'' if r['connected'] else ' (not connected right now: open that profile and click Connect)'}")
        print("New Claude sessions will use it; in a running session ask Claude to select it.")
    else:
        print("That profile's device isn't mapped yet. In Claude: run list_connected_browsers once "
              "(or `cic calibrate`), then this choice applies automatically.")


def cmd_label(a):
    s = st.load()
    hits = [d for d in s["devices"] if d.startswith(a.device)]
    if len(hits) != 1:
        sys.exit(f"device '{a.device}' matches {len(hits)} devices")
    from cic import safe
    s["devices"][hits[0]]["label"] = safe(a.text) or None
    st.save(s)
    print(f"{hits[0]} → {a.text or '(label cleared)'}")


def cmd_map(a):
    """Manually map a device to a profile (when scan/calibrate can't)."""
    s = st.load()
    hits = [d for d in s["devices"] if d.startswith(a.device)]
    if a.profile.lower() in ("remote", "other", "other-computer"):
        if len(hits) != 1:
            sys.exit(f"device '{a.device}' matches {len(hits)} devices")
        d = s["devices"][hits[0]]
        d.pop("profile", None)
        d["remote"] = True
        st.save(s)
        print(f"{hits[0]} → other computer ({dev.device_label(s, hits[0])})")
        return
    profs = find(a.profile)
    if len(hits) != 1 or len(profs) != 1:
        sys.exit(f"need exactly one device and one profile (got {len(hits)} / {len(profs)})")
    p = profs[0]
    s["devices"][hits[0]]["profile"] = dev._profile_ref(p, "manual", None)
    s["devices"][hits[0]].pop("remote", None)
    st.save(s)
    print(f"{hits[0]} → {p['display']}")


def cmd_calibrate(a):
    s = st.load()
    profiles, blocked = all_profiles()
    if a.scan:
        todo = [d for d, v in s["devices"].items() if not v.get("profile")] or list(s["devices"])
        # 1) live tabs on this Mac: the window holding the marker tells us the profile
        tabs, errs = list_tabs(None, profiles)
        found = {}
        for did in todo:
            hit = next((t for t in tabs if dev.marker(did) in t["url"]), None)
            if hit and hit["profile"]:
                p = next((p for p in profiles if p["display"] == hit["profile"]), None)
                if p:
                    found[did] = dev._profile_ref(p, "calibrate-live", f"tab {hit['tabId']}")
        # 2) session files (marker tab already closed)
        rest = [d for d in todo if d not in found]
        found.update(dev.calibrate_scan(rest, profiles))
        dev.apply(s, found)
        for did in found:
            s["devices"][did].pop("remote", None)
        for did, ref in found.items():
            print(f"{did} → {ref['display']}")
        missing = [d for d in todo if d not in found]
        for did in missing:
            if a.remote_if_missing and not errs:
                s["devices"][did]["remote"] = True
                print(f"{did} → other computer (marker tab not found anywhere on this Mac)")
            else:
                print(f"{did}: marker not found on this Mac yet. If Claude opened it, the device is on "
                      f"another computer: `cic map {did[:8]} remote` (or rerun with --remote-if-missing)")
        st.save(s)
        return
    todo = [d for d, v in s["devices"].items() if v.get("connected") and not v.get("profile")]
    if not todo:
        print("Every connected device is already mapped." if s["devices"] else
              "No devices recorded: ask Claude to run list_connected_browsers first.")
        return
    print("Ask Claude to do this for each device, then run `cic calibrate --scan --remote-if-missing`:")
    for did in todo:
        print(f"  select_browser {did}  →  tabs_create_mcp / navigate to https://example.com/#{dev.marker(did)}")


def cmd_tabs(a):
    s = st.load()
    profiles, _ = all_profiles()
    tabs, errors = list_tabs(_mcp_tab_map(s), profiles)
    if a.claude:
        tabs = [t for t in tabs if t["claude"]]
    if a.json:
        print(json.dumps({"tabs": tabs, "errors": errors}, indent=2))
        return
    for e in errors:
        print("!", e)
    wins = {}
    for t in tabs:
        wins.setdefault((t["browserLabel"], t["pid"], t["window"]), []).append(t)
    for (label, pid, w), ts in wins.items():
        prof = ts[0]["profile"] or f"{label} · profile unknown"
        n_claude = sum(t["claude"] for t in ts)
        active = next((t for t in ts if t["active"]), ts[0])
        print(f"\n{prof} · window {w} · {len(ts)} tabs" + (" (incognito)" if ts[0]["incognito"] else "")
              + (f" · ★ {n_claude} Claude tab(s)" if n_claude else ""))
        shown = ts if not a.windows else [t for t in ts if t["claude"] or t["active"]]
        for t in shown:
            mark = ("★" if t["claude"] else " ") + (">" if t["active"] else " ")
            print(f"  {mark} {t['tabId']:<11} {t['title'][:58]:<58} {t['url'][:70]}")
    print(f"\n{len(tabs)} tabs in {len(wins)} windows. ★ = Claude in Chrome tab, > = active. "
          "`cic focus <tabId>` or `cic focus claude`.")
    stray = automation_browsers()
    if stray:
        print("note: ignoring automation/headless browsers: " + ", ".join(f"{x['browser']} pid {x['pid']}" for x in stray))


def cmd_focus(a):
    s = st.load()
    tid = a.tab
    if tid in ("claude", "★"):
        m = _mcp_tab_map(s)
        pref = router.device_for_pref(s, router.get_pref(s))
        ids = [t for t, d in m.items() if d == pref] or list(m)
        if not ids:
            sys.exit("No Claude tabs recorded yet (Claude must call tabs_context_mcp first).")
        tid = str(ids[-1])
    r = focus(tid)
    print(f"focused '{r['title']}' in {r['browser']}" if r["ok"] else f"! {r['error']}")


def build_picker(info):
    """Choices for 'which browser should Claude in Chrome use?', best first."""
    acct = info["account"]
    opts = []
    for d in info["devices"]:
        if not d["connected"]:
            continue
        tags = [t for t, on in (("in use", d["inUse"]), ("default for this account", d["preferred"])) if on]
        remember = ({"profile": d["profile"]["display"]} if d["profile"] and d["where"] == "this Mac"
                    else {"deviceId": d["deviceId"]})
        opts.append({
            "action": "select", "deviceId": d["deviceId"], "label": d["label"][:60], "remember": remember,
            "where": d["where"],
            "description": f"{d['where']}" + (f" · {', '.join(tags)}" if tags else "") + f" · id {d['deviceId'][:8]}",
            "rank": (0 if d["where"] == "this Mac" else 1, 0 if d["preferred"] else 1, 0 if d["inUse"] else 1),
        })
    connected_dirs = {(d["profile"]["browser"], d["profile"]["dir"]) for d in info["devices"]
                      if d["connected"] and d["profile"]}
    for p in info["profiles"]:
        if not p["hasExtension"] or (p["browser"], p["dir"]) in connected_dirs:
            continue
        who = (p.get("signedIn") or {}).get("email")
        mine = p.get("signedInThisAccount")
        opts.append({
            "action": "open", "browser": p["browser"], "dir": p["dir"], "label": f"Open {p['display']}"[:60],
            "open": {"profile": p["display"]}, "remember": {"profile": p["display"]},
            "where": "this Mac",
            "description": ("signed in as this account but not connected: opens it so you can click Connect"
                            if mine else f"opens it to sign in as {acct.get('email')} and Connect"
                            + (f" (now: {who})" if who else "")),
            "rank": (2 if mine else 3, 1, 1),
        })
    opts.sort(key=lambda o: o["rank"])
    for o in opts:
        o.pop("rank")
    return {"account": acct.get("email"), "stale": info["deviceList"]["stale"],
            "listAge": info["deviceList"]["ageSeconds"], "options": opts}


def cmd_picker(a):
    s, info = report.build()
    st.save(s)
    pk = build_picker(info)
    if a.json:
        print(json.dumps(pk, indent=2))
        return
    if pk["stale"]:
        print("! The browser list is stale: in Claude run list_connected_browsers (or /browser-router:browsers).")
    if not pk["options"]:
        print(f"No browsers for {pk['account']}: install Claude in Chrome in a browser profile and click Connect.")
        return
    for i, o in enumerate(pk["options"], 1):
        print(f"{i:>2}. {o['label']:<55} {o['description']}")
    if not sys.stdin.isatty():
        return
    pick = input("Pick a number (Enter to cancel): ").strip()
    if not pick.isdigit() or not 0 < int(pick) <= len(pk["options"]):
        return
    o = pk["options"][int(pick) - 1]
    if o["action"] == "select":
        pref = router.set_pref_device(s, o["deviceId"], o["label"], info["account"]) if o["where"] != "this Mac" \
            else router.set_pref(s, next(p for p in info["profiles"]
                                         if p["display"] == o["label"]), info["account"])
        router.route(s, apply_pairing=True)
        st.save(s)
        print(f"Default for {pk['account']} → {pref['display']}. New sessions use it; in Claude it's selected "
              "the next time browsers are listed.")
    else:
        p = next(p for p in info["profiles"] if p["browser"] == o["browser"] and p["dir"] == o["dir"])
        r = actions.reconnect_prompt(p, pk["account"])
        print(r["instructions"] if r["ok"] else f"! {r['error']}")


def cmd_open(a):
    s, info = report.build()
    hits = find(a.profile, info["profiles"])
    if len(hits) != 1:
        sys.exit(f"'{a.profile}' matches {len(hits)} profiles: " + ", ".join(p["display"] for p in hits))
    r = actions.reconnect_prompt(hits[0], info["account"].get("email"))
    print(r["instructions"] if r["ok"] else f"! {r['error']}")


def cmd_changes(a):
    s, info = report.build()
    st.save(s)
    ev = changes.recent(s, limit=a.limit)
    if a.json:
        print(json.dumps(ev, indent=2))
        return
    import datetime
    for e in ev:
        print(f"{datetime.datetime.fromtimestamp(e['at']).strftime('%b %d %H:%M')}  {e['text']}")
    if not ev:
        print("No changes recorded yet.")


def cmd_refresh(a):
    """Live browser list for the Claude login on disk, from a fresh headless Claude process. Works from
    a session whose own browser link is stuck on an older login. Takes ~20 s and a little usage."""
    import shutil
    import subprocess
    exe = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
    prompt = "Call mcp__claude-in-chrome__list_connected_browsers once and output only its raw JSON."
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE")}
    try:
        r = subprocess.run([exe, "-p", prompt, "--chrome", "--allowedTools",
                            "mcp__claude-in-chrome__list_connected_browsers"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=150, env=env)
    except Exception as e:
        sys.exit(f"! refresh failed: {e}")
    devices = report.parse_devices(r.stdout)
    disk = system.account()
    print(f"Live list for {disk.get('email')} (the login on disk): {len(devices)} browser(s).")
    s, info = report.build(acct=disk)
    st.save(s)
    print(report.text(info, verbose=False))


def cmd_install_cli(a):
    """Link the cic launcher into ~/.local/bin (opt-in; the plugin itself never touches PATH)."""
    src = os.path.join(os.path.dirname(os.path.realpath(__file__)), "scripts", "cic")
    dst_dir = os.path.expanduser("~/.local/bin")
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, "cic")
    if os.path.lexists(dst):
        os.remove(dst)
    os.symlink(src, dst)
    print(f"linked {dst} -> {src}" + ("" if dst_dir in os.environ.get("PATH", "") else
                                       f"\nadd {dst_dir} to your PATH to run `cic`"))


def cmd_doctor(a):
    s, info = report.build(with_version=True)
    st.save(s)
    ok = lambda b: "✓" if b else "✗"  # noqa: E731
    print(f"{ok(not info['blocked'])} Full Disk Access for browser profiles"
          + ("" if not info["blocked"] else f": blocked for {', '.join(info['blocked'])}\n    {report.FDA_FIX}"))
    print(f"{ok(info['account'].get('email'))} Claude account: {info['account'].get('email')}")
    for b in info["browsers"]:
        prof = [p for p in info["profiles"] if p["browser"] == b["key"]]
        ext = [p["name"] for p in prof if p["hasExtension"]]
        print(f"{ok(b['claudeCodeHost'])} {b['label']}: native host {'registered' if b['claudeCodeHost'] else 'MISSING'}"
              f"; extension in: {', '.join(ext) or ('?' if b['label'] in info['blocked'] else 'none')}")
        if not b["claudeCodeHost"] and ext:
            print(f"    fix: Claude in Chrome is installed in {b['label']} but Claude Code can't reach it "
                  "(native host manifest missing). Ask Claude to install it; it is not done automatically.")
    unmapped = [d for d in info["devices"] if not d["profile"] and d["connected"] and d["where"] != "other computer"]
    print(f"{ok(not unmapped)} devices mapped to profiles" + (f": {len(unmapped)} unmapped → `cic calibrate`" if unmapped else ""))
    print(f"{ok(info['preference'])} preferred profile for this account: "
          f"{info['preference']['display'] if info['preference'] else 'none → `cic use`'}")
    stray = automation_browsers()
    print(f"{ok(not stray)} no stray automation browsers" + "".join(
        f"\n    {x['browser']} pid {x['pid']} ({x['args'][:90]}): a leftover test browser; harmless to cic now, "
        f"quit it with `kill {x['pid']}` if you don't need it" for x in stray))
    try:
        tabs, errs = list_tabs()
        print(f"{ok(not errs)} AppleScript tab access" + (f": {'; '.join(errs)}" if errs else f" ({len(tabs)} tabs)"))
    except Exception as e:
        print(f"✗ AppleScript tab access: {e}")


def cmd_forget(a):
    s = st.load()
    if a.what == "pref":
        s["prefs"].pop(system.account().get("key"), None)
    elif a.what == "devices":
        s["devices"] = {}
        s["mcpTabs"] = {}
    st.save(s)
    print("ok")


def main():
    ap = argparse.ArgumentParser(prog="cic", description="Claude-in-Chrome browser router")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("status", help="everything: account, browsers, profiles, devices")
    p.add_argument("--json", action="store_true")
    p.add_argument("--short", action="store_true", help="only profiles with the extension")
    p.set_defaults(f=cmd_status)
    p = sub.add_parser("profiles", help="all browser profiles by name")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_profiles)
    p = sub.add_parser("use", help="choose the default browser profile for the current Claude account")
    p.add_argument("profile", nargs="?", help="name, email, dir or list number")
    p.add_argument("--device", help="a deviceId (prefix) instead, e.g. a browser on another computer")
    p.set_defaults(f=cmd_use)
    p = sub.add_parser("label", help="name a device yourself (e.g. another computer)")
    p.add_argument("device")
    p.add_argument("text", nargs="?")
    p.set_defaults(f=cmd_label)
    p = sub.add_parser("map", help="manually map a deviceId to a profile")
    p.add_argument("device")
    p.add_argument("profile")
    p.set_defaults(f=cmd_map)
    p = sub.add_parser("calibrate", help="map devices to profiles with a marker tab")
    p.add_argument("--scan", action="store_true")
    p.add_argument("--remote-if-missing", action="store_true",
                   help="mark devices whose marker tab isn't on this Mac as another computer")
    p.set_defaults(f=cmd_calibrate)
    p = sub.add_parser("tabs", help="all open tabs (★ = Claude's)")
    p.add_argument("--claude", action="store_true", help="only Claude's tabs")
    p.add_argument("--windows", action="store_true", help="per window: only active + Claude tabs")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_tabs)
    p = sub.add_parser("focus", help="bring a tab to the front (tabId or 'claude')")
    p.add_argument("tab")
    p.set_defaults(f=cmd_focus)
    p = sub.add_parser("picker", help="menu of browsers to use (connected first, then profiles to open)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_picker)
    p = sub.add_parser("open", help="open a browser profile and prompt to Connect Claude in Chrome")
    p.add_argument("profile")
    p.set_defaults(f=cmd_open)
    p = sub.add_parser("changes", help="recent Claude login / extension sign-in changes")
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_changes)
    p = sub.add_parser("refresh", help="live browser list for the login on disk (fresh Claude process, ~20 s)")
    p.set_defaults(f=cmd_refresh)
    p = sub.add_parser("install-cli", help="put `cic` on your PATH (~/.local/bin)")
    p.set_defaults(f=cmd_install_cli)
    p = sub.add_parser("doctor", help="check permissions, native hosts, extension, mapping")
    p.set_defaults(f=cmd_doctor)
    p = sub.add_parser("forget", help="clear the preference for this account, or all devices")
    p.add_argument("what", choices=["pref", "devices"])
    p.set_defaults(f=cmd_forget)
    a = ap.parse_args()
    if not a.cmd:
        a = ap.parse_args(["status", "--short"])
    a.f(a)


if __name__ == "__main__":
    main()
