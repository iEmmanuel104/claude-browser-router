# browser-router: pick the right browser for Claude in Chrome

A Claude Code plugin. When several browsers are connected to
[Claude in Chrome](https://code.claude.com/docs/en/chrome), Claude Code calls them "Browser 1",
"Browser 2" and so on. You can't tell which Chrome profile each one is, or whether it's on this
computer at all. browser-router shows you:

```
Claude-in-Chrome browsers connected to you@example.com (as of 4s ago):
  Brave · Personal                   this Mac         connected
  Chrome · Work (you@company.com)    this Mac         connected, in use
  Browser 3                          other computer   connected
```

and lets you choose from a menu inside Claude Code.

## What it does

- **Names every connected browser** after its real browser and profile (Chrome, Brave, Edge, Arc,
  Vivaldi, Opera, Chromium and the beta/dev/canary editions), and flags browsers on **other computers**.
- **Menu:** `/browser-router:browsers` lists the connected browsers and the profiles you could connect,
  as a clickable question in Claude Code.
- **A default per Claude account:** each Claude login gets its own default profile. When a session
  starts, Claude in Chrome is pointed at that profile.
- **Notices changes:** a new Claude login, or a browser's Claude extension signing into a different
  account. It tells you when a running session is still on an older login, which happens because a
  session keeps the login it started with.
- **Reconnect in one step:** opens the profile you need and shows a notification telling you to click
  the Claude icon, then **Connect**.
- **Tabs** (macOS): lists every open tab by window and profile, marks Claude's tabs with ★, and brings
  any tab to the front.

## Install

```
/plugin marketplace add iEmmanuel104/claude-browser-router
/plugin install browser-router@browser-router
```

Restart Claude Code, then run `/browser-router:browsers`.

**Requirements:** Claude Code with Claude in Chrome set up, and Python 3.8 or later (`python3`).
- **macOS** (full support): give your terminal app **Full Disk Access** (System Settings → Privacy &
  Security → Full Disk Access), then restart it. macOS blocks reading browser profiles without it.
  The first `cic tabs` asks to let the terminal control your browser; allow it.
- **Linux / Windows** (experimental): profile names, extension sign-ins and the browser↔profile
  match work. Tab listing and focus are macOS-only for now.

## Use

In Claude Code: `/browser-router:browsers`, or just ask "which browsers are connected?" or
"use my work Chrome profile".

The `cic` command is on your PATH while the plugin is enabled:

| Command | What it does |
|---|---|
| `cic status` | Everything: Claude login, browsers, profiles and the account each extension is signed into, connected browsers, recent changes |
| `cic picker` | The menu, numbered, in the terminal |
| `cic use "<profile>"` | Make a profile the default for the current Claude account (`--device <id>` for another computer) |
| `cic open "<profile>"` | Open that profile and prompt you to click Connect |
| `cic changes` | Recent login and extension sign-in changes |
| `cic tabs` / `cic focus <tabId>` | All open tabs / bring one to the front (macOS) |
| `cic label <id> "Office iMac"` | Name a browser on another computer |
| `cic doctor` | Check permissions and setup, with fixes |

## How it works

Only Claude can ask Anthropic which browsers are connected (`list_connected_browsers`).
browser-router listens to that call with a hook and works out each device from files already on
your machine:

| Question | Source |
|---|---|
| Profile names and emails | the browser's `Local State` file |
| Which profile a connected browser is | the device id stored in that profile's Claude extension data |
| Which Claude account an extension is signed into | `lastActiveOrgHint` in the extension data |
| Which Claude account a session runs as | recorded when the session starts (`SessionStart` hook) |
| Another computer | a device connected for more than 2 minutes whose id isn't in any local profile |

It writes two things: its own state in `~/.config/cic/state.json`, and, only after you choose a
default, the `chromeExtension.pairedDeviceId` key in `~/.claude.json`. Claude Code uses that key to
decide which browser a session uses. Before the first change it saves a backup as
`~/.claude.json.cic.bak`.

**Privacy:** it sends nothing over the network. It reads browser files only on your machine, and only
to show you this information.

## Limits

- A running Claude Code session keeps the login it started with. After `claude auth login` as another
  account, start a new session (or run `/login` in it) to see that account's browsers.
- A device on another computer can't be matched to a profile from here. Name it with `cic label`.
- Browser data formats are undocumented and may change. Run `cic doctor` if something looks off.

## Develop

```
git clone https://github.com/iEmmanuel104/claude-browser-router
claude --plugin-dir ./claude-browser-router
python3 -m unittest discover -s tests
```

Not affiliated with Anthropic. MIT licensed.
