---
name: browsers
description: Pick which browser and profile Claude in Chrome uses, from a menu of real profile names (not "Browser 1/2"). Use when the user runs /browser-router:browsers; asks which browsers, profiles or computers are connected to Claude in Chrome; wants Claude to work in a specific Chrome, Brave or Edge profile; switched Claude account or browser sign-in; wants to reconnect a browser; or wants to see or jump to open tabs. Also use when several browsers are connected and one must be chosen.
allowed-tools: mcp__claude-in-chrome__list_connected_browsers, mcp__plugin_browser-router_cic__cic_status, mcp__plugin_browser-router_cic__cic_picker, mcp__plugin_browser-router_cic__cic_tabs, mcp__plugin_browser-router_cic__cic_refresh, mcp__plugin_browser-router_cic__cic_doctor
---

# Browser router

This plugin ships `cic_*` MCP tools (`mcp__plugin_browser-router_cic__cic_*`) and an optional `cic` CLI
(the user can put it on PATH with the `install-cli` command).
Its hooks name each connected browser after `list_connected_browsers`, track which Claude account
each session runs as, and record when the Claude login or an extension's sign-in changes.

## Pick a browser (the menu)

1. **Refresh live.** Call `mcp__claude-in-chrome__list_connected_browsers`. Never pick from memory:
   the hook output after it is the current truth for this session's Claude account.
2. **Get the choices** with the `cic_picker` tool. Options come best first:
   - `action: "select"`: a connected browser. `label` is its profile name, `where` says if it's on this
     computer or another one, `deviceId` is what `select_browser` needs, `remember` holds the arguments
     for `cic_set_preferred_profile`.
   - `action: "open"`: a profile on this computer that has the extension but isn't connected for this
     account. `open` holds the arguments for `cic_open_profile`; `remember` as above.
3. **Ask with AskUserQuestion** (one call, two questions):
   - "Which browser should Claude in Chrome use for <account>?", header "Browser": the first 3 options
     (`label` as label, `description` as description, browsers on this computer first), then a last option
     labelled exactly: `Open a confirmation screen in every connected Chrome extension and let me select the right one there.`
     If there are more than 3 options, say the full list is in `cic_picker`.
   - "Make it the default for <account>?", header "Default": "Yes, use it automatically from now on" /
     "Just this session".
4. **Act on the answer:**
   - select → call `select_browser` with its `deviceId`. If default: call `cic_set_preferred_profile`
     with its `remember` arguments.
   - open → call `cic_open_profile` with its `open` arguments. It opens that profile and shows a notification. Tell the user to click
     the Claude icon in that browser's toolbar, sign in as <account>, then click **Connect**. When they
     say it's done, go back to step 1; the new browser then appears under its profile name.
   - the confirmation-screen option → call `switch_browser`, then step 1.
5. Confirm in one line: which browser is in use now and whether it is the default.

Warn the user before using a browser on **another computer** (`where: "other computer"`); actions
would happen on that machine's screen.

## Rules
- **Each session's browser link keeps the Claude account the session started with.** If the hook says
  it differs from the login on disk, `list_connected_browsers` here shows the OLD account's browsers.
  Call `cic_refresh` to show the user the logged-in account's live list (no restart, ~20 s). To *use*
  those browsers this session needs `/restart` (or a new session). If `select_browser` fails with
  "No connected browser", the hook says which account owns that browser: relay it, don't retry.
- If the hook or session context names a default browser for this account, select it: the user already
  chose it as that account's default.
  If that default isn't connected, offer step 4 "open" for it rather than silently using another.
- Report recent changes the hooks mention (login changed, extension now signed in as …) in one line.
- `cic_set_preferred_profile` and `cic_open_profile` change things for the user; call them only when the
  user picked that option.

## Other tools (CLI equivalent in brackets)
| Need | Tool |
|---|---|
| Everything: account, browsers, profiles, who each extension is signed in as, devices, changes | `cic_status` (`cic status`) |
| All open tabs, Claude's marked ★ (macOS) | `cic_tabs`, `windows_only` for a summary (`cic tabs`) |
| Bring a tab to the front (macOS) | `cic_focus_tab` with a tab id or `claude` (`cic focus`) |
| Name a browser on another computer | `cic_label_device` (`cic label`) |
| A connected browser shows no profile | `cic_calibrate`, or `cic_map_device` with a profile or `remote` |
| Something's wrong | `cic_doctor` (`cic doctor`) |
| Recent login / sign-in changes | `cic changes` (also shown in `cic_status`) |

macOS needs **Full Disk Access** for the terminal app to read browser profiles
(System Settings → Privacy & Security → Full Disk Access). State lives in `~/.config/cic/state.json`.
