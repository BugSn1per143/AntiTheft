"""Windows auto-start - relaunch the guardian after a (forced) reboot.

A thief can hold the power button to kill the laptop while the siren wails. So
that the protection - and the stored evidence - comes back the moment the machine
is powered on again, the packaged AntiTheft.exe registers itself under the
per-user Run key. No admin rights needed; it only ever points at the real exe.

Only the frozen exe registers itself (running from source never does), and the
owner's deliberate "Disconnect Server" removes the entry so it stays off.
"""

import sys

APP_NAME = "AntiTheft"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _exe_path():
    """Path to register - only the packaged exe; None when running from source."""
    if getattr(sys, "frozen", False):
        return sys.executable
    return None


def enable():
    """Add the Run-key entry so Windows relaunches us at the next logon."""
    path = _exe_path()
    if not path:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{path}"')
        return True
    except Exception:
        return False


def disable():
    """Remove the Run-key entry (owner stopped the app on purpose)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
        return True
    except FileNotFoundError:
        return True   # already absent
    except Exception:
        return False
