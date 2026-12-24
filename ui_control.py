import json
import time
import sys
import subprocess

from collections import deque
from uuid import uuid4

from CoreFoundation import CFEqual

from ApplicationServices import (
    AXIsProcessTrusted,
    AXUIElementCreateApplication,
    AXUIElementCopyAttributeValue,
    AXUIElementCopyActionNames,
    AXUIElementPerformAction
)


last_observation = None


# ----------------------------
# RELIABLE FOREGROUND DETECTION
# ----------------------------

FOREGROUND_SCRIPT = """
import json
from AppKit import NSWorkspace

app = NSWorkspace.sharedWorkspace().frontmostApplication()

if app is None:
    raise RuntimeError("No active application")

print(json.dumps({
    "name": str(app.localizedName()),
    "pid": int(app.processIdentifier()),
    "bundle_id": str(app.bundleIdentifier() or "")
}))
"""


def get_active_application():

    result = subprocess.run(
        [sys.executable, "-c", FOREGROUND_SCRIPT],
        capture_output=True,
        text=True,
        timeout=5
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip()
            or "Cannot detect active application"
        )

    return json.loads(result.stdout)


# ----------------------------
# ACCESSIBILITY HELPERS
# ----------------------------

def get_attribute(element, attribute):

    error, value = AXUIElementCopyAttributeValue(
        element,
        attribute,
        None
    )

    return value if error == 0 else None


def get_actions(element):

    error, actions = AXUIElementCopyActionNames(
        element,
        None
    )

    return list(actions or []) if error == 0 else []


def get_element_label(element):

    title = get_attribute(element, "AXTitle")
    description = get_attribute(element, "AXDescription")

    return str(title or description or "")


# ----------------------------
# INTERFACE INSPECTION
# ----------------------------

def inspect_active_application(
    max_depth=6,
    max_elements=100
):

    global last_observation

    last_observation = None

    if not AXIsProcessTrusted():
        raise PermissionError("Accessibility permission required")

    app = get_active_application()

    root = AXUIElementCreateApplication(app["pid"])

    window = get_attribute(root, "AXFocusedWindow")

    if window is None:
        raise RuntimeError("No accessible focused window")

    queue = deque([(window, 0)])

    elements = []
    references = {}

    truncated = False
    observation_id = uuid4().hex

    while queue and len(elements) < max_elements:

        element, depth = queue.popleft()

        element_id = len(elements) + 1

        role = str(get_attribute(element, "AXRole") or "")

        elements.append({
            "id": element_id,
            "role": role,
            "label": get_element_label(element),
            "actions": get_actions(element),
            "depth": depth
        })

        references[element_id] = element

        children = get_attribute(element, "AXChildren")

        if children:

            if depth < max_depth:

                for child in children:
                    queue.append((child, depth + 1))

            else:
                truncated = True

    result = {
        "observation_id": observation_id,
        "application": app,
        "elements": elements,
        "truncated": truncated or bool(queue)
    }

    last_observation = {
        "result": result,
        "references": references,
        "window": window,
        "timestamp": time.monotonic()
    }

    return result


# ----------------------------
# SINGLE ELEMENT ACTION
# ----------------------------

def click_element(observation_id: str, element_id: int):

    global last_observation

    snapshot = last_observation

    if snapshot is None:
        raise ValueError("Inspect the application first")

    result = snapshot["result"]

    if result["observation_id"] != observation_id:
        raise ValueError("Invalid observation")

    last_observation = None

    if time.monotonic() - snapshot["timestamp"] > 30:
        raise ValueError("Observation expired")

    return _press(snapshot, element_id)


def _press(snapshot, element_id):
    result = snapshot["result"]
    active_app = get_active_application()

    if active_app != result["application"]:
        raise RuntimeError("Active application has changed")

    root = AXUIElementCreateApplication(active_app["pid"])

    window = get_attribute(root, "AXFocusedWindow")

    if window is None or not CFEqual(
        window,
        snapshot["window"]
    ):
        raise RuntimeError("Focused window has changed")

    element = snapshot["references"].get(element_id)

    if element is None:
        raise ValueError("Invalid element ID")

    original = next(
        item for item in result["elements"]
        if item["id"] == element_id
    )

    current_role = str(
        get_attribute(element, "AXRole") or ""
    )

    current_label = get_element_label(element)

    if (
        current_role != original["role"]
        or current_label != original["label"]
    ):
        raise RuntimeError("Element has changed")

    if not current_label:
        raise ValueError("Cannot press unidentified element")

    enabled = get_attribute(element, "AXEnabled")

    if enabled is not None and not bool(enabled):
        raise RuntimeError("Element is disabled")

    if "AXPress" not in get_actions(element):
        raise ValueError("Element cannot be pressed")

    error = AXUIElementPerformAction(
        element,
        "AXPress"
    )

    if error != 0:
        raise RuntimeError(
            f"Accessibility action failed: {error}"
        )

    return {
        "status": "action_requested",
        "application": active_app["name"],
        "element": current_label
    }


# ----------------------------
# LABEL BASED CLICKING
# ----------------------------

def click_by_label(label: str, expected_app: str):

    snapshot = inspect_active_application()

    if (
        snapshot["application"]["name"].casefold()
        != expected_app.casefold()
    ):
        raise RuntimeError("Unexpected active application")

    matches = [
        element
        for element in snapshot["elements"]
        if element["label"].casefold() == label.casefold()
        and "AXPress" in element["actions"]
    ]

    if len(matches) != 1:
        raise ValueError("Element not found or ambiguous")

    return click_element(
        snapshot["observation_id"],
        matches[0]["id"]
    )


# ----------------------------
# BATCH ACTION EXECUTION
# ----------------------------

def press_sequence(labels, expected_bundle_id):
    global last_observation
    try:
        return _sequence(labels, expected_bundle_id)
    except Exception:
        last_observation = None
        raise


def _sequence(labels, expected_bundle_id):

    if (
        not isinstance(labels, list)
        or not 1 <= len(labels) <= 12
        or not all(isinstance(label, str) for label in labels)
    ):
        raise ValueError("Invalid action sequence")

    start = time.perf_counter()

    snapshot = inspect_active_application()

    application = snapshot["application"]

    if application["bundle_id"] != expected_bundle_id:
        raise RuntimeError("Unexpected active application")

    original = last_observation
    initial_window = original["window"]
    fixed_keypad = expected_bundle_id == "com.apple.calculator"

    completed = []

    for label in labels:

        if snapshot["application"]["pid"] != application["pid"]:
            raise RuntimeError("Application changed")

        if not CFEqual(
            last_observation["window"],
            initial_window
        ):
            raise RuntimeError("Window changed")

        if snapshot["truncated"]:
            raise RuntimeError("Interface inspection incomplete")

        matches = [
            element
            for element in snapshot["elements"]
            if element["label"].casefold() == label.casefold()
            and "AXPress" in element["actions"]
        ]

        if len(matches) != 1:
            raise ValueError(
                f"Control not found or ambiguous: {label}"
            )

        if fixed_keypad:
            # Recheck PID, window, role, label, enabled and AXPress for every key.
            if time.monotonic() - original["timestamp"] > 30:
                raise ValueError("Keypad observation expired")
            _press(original, matches[0]["id"])
        else:
            click_element(snapshot["observation_id"], matches[0]["id"])

        completed.append(label)

        print("Pressed:", label, flush=True)

        time.sleep(0.1)
        if not fixed_keypad or len(completed) == len(labels):
            snapshot = inspect_active_application()

    if snapshot["application"] != application or snapshot["truncated"]:
        raise RuntimeError("Cannot verify final interface")

    if not CFEqual(last_observation["window"], initial_window):
        raise RuntimeError("Window changed before verification")

    return {
        "status": "actions_requested",
        "application": application["name"],
        "actions": completed,
        "execution_time": round(
            time.perf_counter() - start,
            2
        )
    }


# ----------------------------
# TESTING
# ----------------------------

if __name__ == "__main__":

    print("Switch to Calculator within 5 seconds.")

    time.sleep(5)

    result = inspect_active_application()

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    ))


def running_apps(name):
    """Use fresh AppKit state even when the voice loop has no Cocoa event loop."""
    script = """
import json, sys
from AppKit import NSWorkspace
print(json.dumps([
    dict(name=str(a.localizedName()), pid=int(a.processIdentifier()),
         bundle_id=str(a.bundleIdentifier() or ''))
    for a in NSWorkspace.sharedWorkspace().runningApplications()
    if a.activationPolicy() == 0 and a.localizedName()
    and str(a.localizedName()).casefold() == sys.argv[1]
]))
"""
    return json.loads(subprocess.check_output(
        [sys.executable, "-c", script, name], text=True, timeout=5
    ))


def change_window(name, minimize, expected=None):
    """Act on one AX window only. Named requests can target a background app."""
    from ApplicationServices import AXUIElementSetAttributeValue
    global last_observation
    last_observation = None
    if not AXIsProcessTrusted():
        return "Please enable Accessibility for the app running NEXUS."
    if expected is not None:
        app = get_active_application()
        if app != expected:
            return "The active app changed. Please name the app."
    else:
        aliases = {"calc": "calculator", "cal": "calculator", "settings": "system settings",
                   "visual studio code": "code", "vs code": "code"}
        matches = running_apps(aliases.get(name, name))
        if not matches:
            return f"I couldn't find a running app called {name}."
        if len(matches) != 1:
            return "Several apps match that name. I left them alone."
        app = matches[0]

    root = AXUIElementCreateApplication(app["pid"])
    def candidates():
        return [w for w in (get_attribute(root, "AXWindows") or [])
                if get_attribute(w, "AXRole") == "AXWindow"
                and get_attribute(w, "AXSubrole") in ("AXStandardWindow", None)
                and get_attribute(w, "AXMinimized") is not None]

    windows = candidates()
    if not windows:
        return f"I couldn't find a controllable window for {app['name']}."
    if len(windows) > 1:
        return f"{app['name']} has several windows. I left them unchanged."
    window = windows[0]
    state = "minimized" if minimize else "restored"
    if get_attribute(window, "AXMinimized") == minimize:
        return f"{app['name']} is already {state}."
    if expected is not None and get_active_application() != expected:
        return "The active app changed. Please name the app."
    current = candidates()
    if len(current) != 1 or not CFEqual(current[0], window):
        return "The window changed. Please try again."
    error = AXUIElementSetAttributeValue(window, "AXMinimized", minimize)
    if error:
        print("AXMinimized error:", error)
        return "macOS declined that window change. Check whether the app is in full screen."
    for _ in range(20):
        if get_attribute(window, "AXMinimized") == minimize:
            return f"{app['name']} is {state}."
        time.sleep(0.05)
    return "I requested the change but couldn't verify the window state."
