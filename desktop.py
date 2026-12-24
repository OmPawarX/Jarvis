import os
import sys
import subprocess
import time
from pathlib import Path
import app_state


def discover_applications():
    directories = [
        Path("/Applications"),
        Path("/System/Applications"),
        Path.home() / "Applications"
    ]

    applications = []

    for directory in directories:
        if not directory.exists():
            continue

        for root, folders, _ in os.walk(directory):
            for folder in folders[:]:
                if folder.endswith(".app"):
                    applications.append({
                        "name": Path(folder).stem,
                        "path": str(Path(root) / folder)
                    })

                    folders.remove(folder)

    return applications


def open_application(app_name: str):
    app_name = app_name.strip()

    if not app_name or app_name.startswith("-") or "/" in app_name:
        raise ValueError("Invalid application name")

    matches = app_state.matches(app_name)
    if len(matches)>1:
        raise ValueError("Several running apps match that name. Please use the full name.")
    existing = matches[0] if matches else None
    if existing:
        state = app_state.window_state(existing, restore=True)
        result = dict(status="activation_requested",application=existing["name"],pid=existing["pid"])
        if existing["active"] and not existing["hidden"] and state=="normal":
            result["status"]="already_active"
            return result
        path = existing.get("path","")
        args = [path] if path.startswith("/") and path.endswith(".app") else ["-a",existing["name"]]
    else:
        result = dict(status="launch_requested",application=app_name)
        args = ["-a",app_state.NAMES.get(app_state.canonical(app_name),app_name)]
    subprocess.run(["/usr/bin/open",*args],check=True,capture_output=True,text=True,timeout=10)
    return result


def type_text(app_name: str, text: str):

    if not text or not text.isascii() or not text.isprintable():
        raise ValueError("Provide plain ASCII text")

    script = '''
    on run argv
        set targetApp to item 1 of argv
        set inputText to item 2 of argv

        tell application "System Events"
            set activeApp to name of first application process whose frontmost is true

            if activeApp is not equal to targetApp then
                error ("Wrong active application: " & activeApp)
            end if

            keystroke inputText
        end tell
    end run
    '''

    print(f"Switch to {app_name} within 7 seconds...", flush=True)

    time.sleep(7)

    try:
        subprocess.run(
            ["/usr/bin/osascript", "-e", script, app_name, text],
            check=True,
            capture_output=True,
            text=True,
            timeout=20
        )

    except subprocess.CalledProcessError as error:
        raise RuntimeError(error.stderr.strip()) from None

    return {
        "status": "keystrokes_sent",
        "application": app_name
    }


def close_application(name, expected_pid=None):
    import subprocess
    import json
    aliases = {
        "cal": "calculator",
        "calc": "calculator",
        "settings": "system settings",
        "vs code": "code"
    }
    name = name.strip().casefold()
    name = aliases.get(name, name)
    protected = {
        "finder",
        "terminal",
        "code",
        "iterm2",
        "python"
    }
    if name in protected:
        return "I'm keeping that application open during development."
    script = """
import json
import sys
from AppKit import NSWorkspace
name = sys.argv[1]
apps = [
    app
    for app in NSWorkspace.sharedWorkspace().runningApplications()
    if app.activationPolicy() == 0
    and app.localizedName()
    and str(app.localizedName()).casefold() == name
]
if len(apps) == 0:
    print(json.dumps({"status": "absent"}))
elif len(apps) > 1:
    print(json.dumps({"status": "ambiguous"}))
else:
    app = apps[0]
    pid = int(app.processIdentifier())
    title = str(app.localizedName())
    requested = (not sys.argv[2] or str(pid) == sys.argv[2]) and bool(app.terminate())
    print(json.dumps({
        "status": "requested" if requested else "failed",
        "pid": pid,
        "name": title
    }))
"""
    result = subprocess.run(
        [sys.executable, "-c", script, name, str(expected_pid or "")],
        capture_output=True,
        text=True,
        check=True,
        timeout=8
    )
    info = json.loads(result.stdout)
    if info["status"] == "absent":
        return f"{name} isn't currently running."
    if info["status"] == "ambiguous":
        return "I found multiple matching applications."
    if info["status"] != "requested":
        return "I couldn't request that application to close."
    pid = str(info["pid"])
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        check = subprocess.run(
            ["/bin/ps", "-p", pid, "-o", "pid="],
            capture_output=True,
            text=True
        )
        if check.returncode == 1 and not check.stdout.strip():
            return f"{info['name']} is closed."
        time.sleep(0.15)
    return (
        f"I requested {info['name']} to close. "
        "Please check for any pending prompts."
    )
