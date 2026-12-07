---
name: browsers
description: Pick which browser and profile Claude in Chrome uses, from a menu of real profile names (not "Browser 1/2"). Use when the user runs /browser-router:browsers; asks which browsers, profiles or computers are connected to Claude in Chrome; wants Claude to work in a specific Chrome, Brave or Edge profile; switched Claude account or browser sign-in; wants to reconnect a browser; or wants to see or jump to open tabs. Also use when several browsers are connected and one must be chosen.
---

# Browser router

This plugin ships a `cic` command (on PATH while the plugin is enabled) and `cic_*` MCP tools.
Its hooks name each connected browser after `list_connected_browsers`, track which Claude account
each session runs as, and record when the Claude login or an extension's sign-in changes.

## Pick a browser (the menu)

1. **Refresh live.** Call `mcp__claude-in-chrome__list_connected_browsers`. Never pick from memory:
   the hook output after it is the current truth for this session's Claude account.
2. **Get the choices.** Run `cic picker --json` (or the `cic_picker` MCP tool). Options come best first:
   - `action: "select"`: a connected browser. `label` is its profile name, `where` says if it's on this
     computer or another one, `deviceId` is what `select_browser` needs, `remember` saves it as default.
   - `action: "open"`: a profile on this computer that has the extension but isn't connected for this
     account. `openCommand` opens it, `remember` saves it as default.
3. **Ask with AskUserQuestion** (one call, two questions):
   - "Which browser should Claude in Chrome use for <account>?", header "Browser": the first 3 options
     (`label` as label, `description` as description, browsers on this computer first), then a last option
     labelled exactly: `Open a confirmation screen in every connected Chrome extension and let me select the right one there.`
     If there are more than 3 options, say the full list is in `cic picker`.
   - "Make it the default for <account>?", header "Default": "Yes, use it automatically from now on" /
     "Just this session".
4. **Act on the answer:**
   - select → call `select_browser` with its `deviceId`. If default: run its `remember` command.
   - open → run its `openCommand`. It opens that profile and shows a notification. Tell the user to click
     the Claude icon in that browser's toolbar, sign in as <account>, then click **Connect**. When they
     say it's done, go back to step 1; the new browser then appears under its profile name.
   - the confirmation-screen option → call `switch_browser`, then step 1.
5. Confirm in one line: which browser is in use now and whether it is the default.

Warn the user before using a browser on **another computer** (`where: "other computer"`); actions
would happen on that machine's screen.

## Rules
- If the hook says this session runs as an older Claude login than the one on disk, say so: the
  user must start a new session or run `/login` here to use the new account's browsers.
- If the hook or session context names a default browser for this account, select it without asking.
  If that default isn't connected, offer step 4 "open" for it rather than silently using another.
- Report recent changes the hooks mention (login changed, extension now signed in as …) in one line.
- `cic use` and `cic open` change things for the user; run them only when the user picked that option.

## Other commands
| Need | Command |
|---|---|
| Everything: account, browsers, profiles, who each extension is signed in as, devices, changes | `cic status` (`--json`) |
| Recent Claude login / extension sign-in changes | `cic changes` |
| All open tabs, Claude's marked ★ (macOS) | `cic tabs` (`--windows` for a summary) |
| Bring a tab to the front (macOS) | `cic focus <tabId>` or `cic focus claude` |
| Name a browser on another computer | `cic label <deviceId-prefix> "Office iMac"` |
| A connected browser shows no profile | `cic calibrate` (marker tab), or `cic map <id> "<profile>"` / `cic map <id> remote` |
| Something's wrong | `cic doctor` |

macOS needs **Full Disk Access** for the terminal app to read browser profiles
(System Settings → Privacy & Security → Full Disk Access). State lives in `~/.config/cic/state.json`.
