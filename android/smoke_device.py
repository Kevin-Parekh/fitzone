"""Install the signed release and exercise first-run and relaunch in airplane mode."""
from pathlib import Path
import re
import subprocess
import sys
import time
from xml.etree import ElementTree

APP = "com.fitzone.gym"


def adb(*args, check=True):
    return subprocess.run(["adb", *args], check=check, capture_output=True, timeout=120).stdout


def shell(*args):
    return adb("shell", *args)


def screen():
    shell("uiautomator", "dump", "/sdcard/fitzone-ui.xml")
    xml = adb("exec-out", "cat", "/sdcard/fitzone-ui.xml")
    return ElementTree.fromstring(xml)


def wait_for(*labels, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            root = screen()
        except (ElementTree.ParseError, subprocess.CalledProcessError):
            continue
        for node in root.iter("node"):
            message = node.get("text", "")
            if message.startswith(("FitZone could not", "Internal Server Error")):
                raise AssertionError(message)
        for label in labels:
            for node in root.iter("node"):
                if label in (node.get("text"), node.get("content-desc"), node.get("resource-id")):
                    return label, node
        time.sleep(0.5)
    raise AssertionError(f"Did not see {labels!r}")


def tap(node):
    left, top, right, bottom = map(int, re.findall(r"\d+", node.get("bounds")))
    shell("input", "tap", str((left + right) // 2), str((top + bottom) // 2))


def enter(value):
    shell("input", "text", value.replace(" ", "%s"))


def edit_fields():
    return [node for node in screen().iter("node") if node.get("class") == "android.widget.EditText"]


def hide_keyboard():
    state = shell("dumpsys", "input_method").decode()
    if re.search(r"\bmInputShown\s*=\s*true\b", state):
        shell("input", "keyevent", "KEYCODE_BACK")
        time.sleep(0.4)


def fill_fields(values, skip=0):
    for index, value in enumerate(values, skip):
        hide_keyboard()
        fields = edit_fields()
        if len(fields) <= index:
            raise AssertionError(f"Expected input field {index + 1}, saw {len(fields)}")
        tap(fields[index])
        for _ in range(5):
            if edit_fields()[index].get("focused") == "true":
                break
            shell("input", "keyevent", "KEYCODE_TAB")
        else:
            raise AssertionError(f"Could not focus input field {index + 1}")
        enter(value)
    hide_keyboard()


def launch():
    shell("am", "start", "-W", "-n", f"{APP}/.MainActivity")


def main(apk):
    adb("install", "-r", str(apk))
    shell("wm", "size", "1080x2400")
    shell("wm", "density", "300")
    shell("settings", "put", "secure", "show_ime_with_hard_keyboard", "0")
    shell("cmd", "connectivity", "airplane-mode", "enable")
    shell("svc", "wifi", "disable")
    shell("svc", "data", "disable")
    try:
        launch()
        wait_for("Your name", "name", timeout=65)
        fill_fields(("Offline Admin", "9988776655", "FitZonePass123", "FitZonePass123"), skip=1)
        _, create = wait_for("Create admin account", timeout=20)
        tap(create)
        wait_for("Total members", "Admin dashboard", timeout=90)
        print("Created the administrator in airplane mode.", flush=True)

        shell("am", "force-stop", APP)
        launch()
        label, _ = wait_for("Mobile number", "mobile", "Total members", "Admin dashboard")
        if label in ("Mobile number", "mobile"):
            fill_fields(("9988776655", "FitZonePass123"))
            _, login = wait_for("Log in")
            tap(login)
            wait_for("Total members", "Admin dashboard")
        print("Reopened the persisted administrator after force-stop.", flush=True)
    except Exception:
        print(adb("logcat", "-d", "-s", "FitZone:V", "python.stderr:V", "python.stdout:V",
                  "AndroidRuntime:E", "chromium:E", check=False).decode(errors="replace"))
        print(adb("exec-out", "cat", "/sdcard/fitzone-ui.xml", check=False).decode(errors="replace"))
        subprocess.run(["adb", "exec-out", "screencap", "-p"], stdout=Path("fitzone-emulator.png").open("wb"))
        raise
    finally:
        shell("cmd", "connectivity", "airplane-mode", "disable")
        shell("wm", "size", "reset")
        shell("wm", "density", "reset")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
