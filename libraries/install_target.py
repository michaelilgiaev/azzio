"""Post-clone fixups the scripted installer runs inside the target chroot.

The live ISO is an archiso rootfs. `azzioinstall` clones that rootfs onto the
target disk, so the installed system inherits two live-only artifacts:

  * archiso's mkinitcpio preset and an empty /boot (the kernel image survives
    only under /usr/lib/modules). `mkinitcpio -P` on that state fails or builds
    an initramfs that cannot boot a disk.
  * the live OpenBox autostart, which opens the install terminal at every login
    and forces a fixed us,il keyboard, plus the installer launchers.

Both install paths (interactive `--cli` and unattended `--instant`) embed the
command blocks below verbatim so they cannot drift.
"""

from __future__ import annotations

from packages import openbox as _openbox

LIVE_USER = "main"

INSTALLER_SKEL_LAUNCHER = "/etc/skel/Desktop/azzioinstall.desktop"
INSTALLED_SKEL_OPENBOX_AUTOSTART = "/etc/skel/.config/openbox/autostart"
INSTALLED_AUTOSTART_SRC = _openbox.INSTALLED_AUTOSTART_STAGING_PATH
INSTALLER_MENU_DESKTOP = _openbox.INSTALL_MENU_DESKTOP_PATH
INSTALLER_WRAPPER = _openbox.INSTALL_WRAPPER_PATH
LIVE_INSTALL_TERMINAL = _openbox.LIVE_INSTALL_TERMINAL_PATH

# The preset the `linux` package installs (mkinitcpio %KERNELBASE% -> "linux").
# archiso replaces it with PRESETS=('archiso'); the clone must put this back
# before mkinitcpio runs.
STOCK_LINUX_PRESET = """\
# mkinitcpio preset file for the 'linux' package

ALL_config="/etc/mkinitcpio.conf"
ALL_kver="/boot/vmlinuz-linux"

PRESETS=('default' 'fallback')

#default_config="/etc/mkinitcpio.conf"
default_image="/boot/initramfs-linux.img"
#default_options=""

#fallback_config="/etc/mkinitcpio.conf"
fallback_image="/boot/initramfs-linux-fallback.img"
fallback_options="-S autodetect"
"""

_PRESET_PATH = "/etc/mkinitcpio.d/linux.preset"
_ARCHISO_CONF_PATH = "/etc/mkinitcpio.conf.d/archiso.conf"
_MODULES_DIR = "/usr/lib/modules"
_TARGET_KERNEL = "/boot/vmlinuz-linux"


def installer_cleanup_command(home: str) -> str:
    """Shell that strips live-only installer state from the installed account.

    `home` is the account home the installed OpenBox session reads. The CLI
    installer renames `main` first, so it passes ``/home/$az_login`` (expanded
    by the chroot shell). Deletes the Desktop launcher, the menu entry, the
    `azzioinstall` wrapper, and the live kitty launcher, then overwrites the
    inherited autostart (home and skel) with the installed variant staged
    on the ISO.
    """
    desktop_launcher = f"{home}/Desktop/azzioinstall.desktop"
    autostart = f"{home}/.config/openbox/autostart"
    return (
        "set -e\n"
        f"rm -f {desktop_launcher}\n"
        f"rm -f {INSTALLER_SKEL_LAUNCHER}\n"
        f"rm -f {INSTALLER_MENU_DESKTOP}\n"
        f"rm -f {INSTALLER_WRAPPER}\n"
        f"rm -f {LIVE_INSTALL_TERMINAL}\n"
        f"cp -f {INSTALLED_AUTOSTART_SRC} {autostart}\n"
        f"cp -f {INSTALLED_AUTOSTART_SRC} {INSTALLED_SKEL_OPENBOX_AUTOSTART}\n"
        # Numeric uid:gid. usermod -l preserves 1000:998, and the line needs
        # no username lookup. The skel copy stays root-owned.
        f"chown 1000:998 {autostart}"
    )


def mkinitcpio_reset_command() -> str:
    """Shell that makes `mkinitcpio -P` build a disk-bootable initramfs.

    1. Copy /usr/lib/modules/<kver>/vmlinuz to /boot/vmlinuz-linux (mkarchiso
       empties /boot; the pacman hook that would restore it never runs).
    2. Replace the archiso preset with the stock `linux` preset.
    3. Remove the archiso conf.d drop-in so its HOOKS cannot override the
       installed mkinitcpio.conf.
    """
    return (
        "set -e\n"
        f"find {_MODULES_DIR} -maxdepth 2 -name vmlinuz -exec install -Dm644 {{}} {_TARGET_KERNEL} \\;\n"
        f"test -r {_TARGET_KERNEL}\n"
        "mkdir -p /etc/mkinitcpio.d\n"
        f"cat > {_PRESET_PATH} <<'EOF'\n"
        f"{STOCK_LINUX_PRESET}"
        "EOF\n"
        f"rm -f {_ARCHISO_CONF_PATH}"
    )
