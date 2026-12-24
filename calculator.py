"""Calculator controls and readback. Keep UI actions separate from parsing."""
import re
import time
from decimal import Decimal

CALCULATOR = "com.apple.calculator"


def focus_calculator():
    import ui_control as ui
    from desktop import open_application
    info = open_application("Calculator")
    pid = info.get("pid") if isinstance(info,dict) else None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        active = ui.get_active_application()
        if active["bundle_id"] == CALCULATOR and (not pid or active["pid"] == pid):
            try:
                snapshot = ui.inspect_active_application()
                if snapshot["application"] != active:
                    raise RuntimeError("Focus changed")
                if any(e["role"]=="AXButton" and e["label"]=="0" for e in snapshot["elements"]):
                    return snapshot
            except PermissionError:
                raise
            except RuntimeError:
                pass  # The window may still be reopening. No keys have been pressed.
        time.sleep(0.1)
    raise RuntimeError("Calculator's keypad didn't become ready")


def read_number(values):
    cleaned = {
        re.sub(
            r"[\u200e\u200f\u2066-\u2069]",
            "",
            str(value)
        ).strip().replace("−", "-")
        for value in values
    }
    numbers = [
        value
        for value in cleaned
        if re.fullmatch(
            r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",
            value
        )
    ]
    if len(numbers) != 1:
        raise RuntimeError(
            f"Unclear display: {cleaned}"
        )
    return numbers[0]


def read_display(snapshot):
    import ui_control as ui
    if (
        snapshot["application"]["bundle_id"]
        != CALCULATOR
    ):
        raise RuntimeError("Wrong application")
    if snapshot["truncated"]:
        raise RuntimeError(
            "Incomplete interface inspection"
        )
    if ui.last_observation["result"] is not snapshot:
        raise RuntimeError("Stale display")
    values = []
    for element in snapshot["elements"]:
        if element["role"] != "AXStaticText":
            continue
        reference = ui.last_observation[
            "references"
        ][element["id"]]
        value = ui.get_attribute(
            reference,
            "AXValue"
        )
        if value is not None:
            values.append(str(value))
    result = read_number(values)
    print("Actual result:", result)
    return result


def clear_calculator():
    import ui_control as ui
    snapshot = focus_calculator()
    for _ in range(2):
        buttons = {
            item["label"]
            for item in snapshot["elements"]
            if "AXPress" in item["actions"]
        }
        key = next(
            (
                name for name in (
                    "All Clear",
                    "AC",
                    "Clear",
                    "C"
                )
                if name in buttons
            ),
            None
        )
        if key is None:
            raise RuntimeError(
                "Clear button unavailable"
            )
        ui.press_sequence(
            [key],
            CALCULATOR
        )
        snapshot = ui.last_observation["result"]
        if key in ("All Clear", "AC"):
            value = read_display(snapshot)
            if re.fullmatch(
                r"0(?:\.0+)?",
                value
            ):
                return
    raise RuntimeError(
        "Unable to reset Calculator"
    )


def calculate(a, operation, b):
    x, y = int(a), int(b)
    a, b = str(x), str(y)
    if min(x, y) < 0 or max(len(a), len(b)) > 4:
        return (
            "I can use up to four digits "
            "per number for now."
        )
    if operation == "Divide" and y == 0:
        return "I can't divide by zero."
    expected = {
        "Add": x + y,
        "Subtract": x - y,
        "Multiply": x * y
    }
    if operation == "Percent":
        answer = Decimal(x*y) / 100
    elif operation == "Divide":
        answer = Decimal(x) / Decimal(y)
    else:
        answer = Decimal(expected[operation])
    import ui_control as ui
    clear_calculator()
    keys = [*a, "Per cent", "Multiply", *b, "Equals"] if operation == "Percent" else [*a, operation, *b, "Equals"]
    ui.press_sequence(
        keys,
        CALCULATOR
    )
    snapshot = ui.last_observation["result"]
    value = read_display(snapshot)
    actual = Decimal(value.replace(",", ""))
    if abs(actual - answer) > Decimal("1e-10"):
        return (
            f"Calculator shows {value}. "
            "I couldn't verify it."
        )
    app = snapshot["application"].copy()
    return app, answer, value
