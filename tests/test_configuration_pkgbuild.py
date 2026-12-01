"""pkgbuild -- the Azzio-authored package recipes.

These PKGBUILDs are Python f-strings emitted to disk and then fed verbatim to
makepkg. The failure modes that matter here:

  1. LibreWolf must NOT be a recipe. Arch ships extra/librewolf; a Codeberg
     tarball URL or a bsys6 git source would 404 the build (Codeberg) or
     compile Firefox for hours. The manifest names `librewolf` and pacman
     downloads it. Both tiers emit only file_manager.

  2. f-string brace-doubling. Every literal shell brace in the file_manager
     recipe is written '{{'/'}}' so the f-string collapses it to a single
     '{'/'}'. A missed doubling leaks a stray brace.

Pure string logic -- no filesystem, no network, no makepkg invoked.
"""

from __future__ import annotations

import pkgbuild


# --- LibreWolf is the Arch package, not a recipe --------------------------

def test_librewolf_is_not_a_recipe():
    # Arch extra/librewolf is downloaded by pacman. A recipe named librewolf would
    # exclude it from `pacman -Sw` and send makepkg at Codeberg again.
    for full in (False, True):
        names = [name for name, _files in pkgbuild.recipe_dirs(full)]
        assert names == ["file_manager"]
        assert "librewolf" not in names
    for gone in (
        "pkgbuild_librewolf",
        "pkgbuild_librewolf_src",
        "librewolf_desktop",
        "LIBREWOLF_VERSION",
        "LIBREWOLF_PKGVER",
        "LIBREWOLF_SHA256",
        "LIBREWOLF_PGP_KEY",
    ):
        assert not hasattr(pkgbuild, gone), gone


def test_no_recipe_contacts_codeberg():
    # The compile failed on a 404 from codeberg.org's package API. No emitted
    # recipe may name that host, or bsys6, or a generic librewolf tarball.
    for full in (False, True):
        for name, files in pkgbuild.recipe_dirs(full):
            for fn, content in files.items():
                low = content.lower()
                assert "codeberg.org" not in low, f"{name}/{fn}"
                assert "bsys6" not in low, f"{name}/{fn}"
                assert "librewolf-" not in low, f"{name}/{fn}"


# --- brace-doubling invariant ----------------------------------------------

def test_no_leftover_double_braces():
    # Any surviving '{{' or '}}' means an f-string brace was not properly doubled
    # -- the shell would then see a literal double brace and misbehave. Also
    # confirm a real shell expansion ('${...}') survived, proving the collapse
    # actually happened rather than the string being brace-free by accident.
    out = pkgbuild.pkgbuild_file_manager()
    assert "{{" not in out
    assert "}}" not in out
    assert "${" in out


def test_overrides_first_line_is_comment():
    # AutoConfig files: the engine ignores line 1, so it MUST be a comment.
    from packages import librewolf as lw_patch

    first = lw_patch.overrides_cfg().splitlines()[0]
    assert first.startswith("//")


def test_overrides_disables_sanitize_on_shutdown():
    from packages import librewolf as lw_patch

    cfg = lw_patch.overrides_cfg()
    assert (
        'defaultPref("privacy.sanitize.sanitizeOnShutdown", false);' in cfg
    )


def test_overrides_land_on_timedate_home_and_keep_logins():
    # Azzio's default home page is the local timedate site (localhost:49154), and the
    # browser must LAND on it: browser.startup.homepage = that URL AND browser.startup.
    # page = 1 (open the HOME page on startup). This REPLACED the old restore-session
    # (page = 3) behaviour per the spec ("LibreWolf should default to land on it").
    # Logins must still persist though, so browser.sessionstore.privacy_level stays 0
    # (LibreWolf defaults it to 2 = "save no session data", which would log sites out);
    # that + sanitizeOnShutdown=false is the cookie-persistence half.
    from packages import librewolf as lw_patch
    from packages.librewolf import timedate as td

    cfg = lw_patch.overrides_cfg()
    assert f'defaultPref("browser.startup.homepage", "{td.URL}");' in cfg
    assert 'defaultPref("browser.startup.page", 1);' in cfg
    # We open the home page now, NOT restore the previous session.
    assert 'defaultPref("browser.startup.page", 3);' not in cfg
    # Login persistence half is retained.
    assert 'defaultPref("browser.sessionstore.privacy_level", 0);' in cfg
    # network.cookie.lifetimePolicy is OBSOLETE in modern Firefox/LibreWolf (the
    # engine migrates it away and ClearUser()s it), so it must NOT be set anymore.
    assert "network.cookie.lifetimePolicy" not in cfg


def test_overrides_hide_bookmarks_toolbar_by_default():
    # "For quick access" (the bookmarks toolbar, Ctrl+Shift+B) must be HIDDEN by
    # default. LibreWolf ships browser.toolbars.bookmarks.visibility="always"; our
    # override sets it to "never" (hides it on every window AND the new-tab page).
    from packages import librewolf as lw_patch

    cfg = lw_patch.overrides_cfg()
    assert (
        'defaultPref("browser.toolbars.bookmarks.visibility", "never");' in cfg
    )


def test_overrides_follow_system_theme_and_report_prefers_color_scheme():
    # The browser follows the system theme (dark by default), AND -- the fix for the
    # "timedate home page is only ever white" bug -- it must report the REAL
    # prefers-color-scheme to web content. Stock LibreWolf's RFP hard-forces
    # prefers-color-scheme=light, so we swap RFP for FPP with every target except the
    # colour-scheme spoof; only then do ui.systemUsesDarkTheme / content-override (and the
    # timedate page) actually follow the theme.
    from packages import librewolf as lw_patch

    dark = lw_patch.overrides_cfg(dark=True)
    light = lw_patch.overrides_cfg(dark=False)
    # The theme prefs flip with dark/white.
    assert 'defaultPref("ui.systemUsesDarkTheme", 1);' in dark
    assert 'defaultPref("layout.css.prefers-color-scheme.content-override", 0);' in dark
    assert 'defaultPref("ui.systemUsesDarkTheme", 0);' in light
    assert 'defaultPref("layout.css.prefers-color-scheme.content-override", 1);' in light
    # The RFP -> FPP swap (constant in both) that makes prefers-color-scheme reach content.
    for cfg in (dark, light):
        assert 'defaultPref("privacy.resistFingerprinting", false);' in cfg
        assert 'defaultPref("privacy.fingerprintingProtection", true);' in cfg
        assert (
            'defaultPref("privacy.fingerprintingProtection.overrides", '
            '"+AllTargets,-CSSPrefersColorScheme");' in cfg
        )


def test_overrides_delivered_to_profile_path_not_opt():
    # THE load-bearing fact (this was the regression): LibreWolf's AutoConfig loader
    # reads librewolf.overrides.cfg from the user's PROFILE/CONFIG dir
    # (~/.config/librewolf/librewolf/librewolf.overrides.cfg -- doubled "librewolf"),
    # NEVER from /opt. So the override must be delivered as a HOME file by the patch's
    # emit_plan(), and the PKGBUILD must NOT ship it into /opt (a dead file there).
    from packages import librewolf as lw_patch

    plan = lw_patch.emit_plan()
    assert len(plan) == 1
    entry = plan[0]
    assert entry["dest"] == (
        "/home/main/.config/librewolf/librewolf/librewolf.overrides.cfg"
    ), "override must land at the profile path LibreWolf actually reads"
    assert entry["owner"] == "home"          # chowned 1000:998 + mirrored into /etc/skel
    assert entry["builder"]() == lw_patch.overrides_cfg()
    # No recipe installs the override. Arch's package owns /usr/lib/librewolf;
    # the profile file above is the only copy the browser reads.
    for full in (False, True):
        for _name, files in pkgbuild.recipe_dirs(full):
            assert "librewolf.overrides.cfg" not in files
            for content in files.values():
                assert "/opt/librewolf" not in content


# --- recipe_dirs tier dispatch ---------------------------------------------

def test_recipe_dirs_default_tier():
    # Both tiers: only file_manager. The recipe-dir key equals the produced
    # package name so the staleness gate globs file_manager-*.pkg.tar.zst.
    dirs = pkgbuild.recipe_dirs(False)
    names = [name for name, _ in dirs]
    assert names == ["file_manager"]
    assert set(dict(dirs)["file_manager"]) == {"PKGBUILD"}


def test_recipe_dirs_full_tier():
    # --full-compile does not add a LibreWolf recipe.
    dirs = pkgbuild.recipe_dirs(True)
    names = [name for name, _ in dirs]
    assert names == ["file_manager"]
    assert set(dict(dirs)["file_manager"]) == {"PKGBUILD"}
    assert dict(dirs) == dict(pkgbuild.recipe_dirs(False))


def test_file_manager_configure_enables_maintainer_mode():
    # REGRESSION: the vendored file-manager source is a git checkout, so it ships NO pre-generated
    # built sources (thunar-marshal.c/.h, the gdbus-codegen stubs, thunar-resources.c). Those
    # are produced by rules gated behind `if MAINTAINER_MODE` in thunar/Makefile.am, and the
    # tree's configure.ac uses the bare AM_MAINTAINER_MODE() which DEFAULTS OFF. Because the
    # recipe runs its own ./configure (NOCONFIGURE=1 stops autogen before it would pass the flag
    # itself), we MUST pass --enable-maintainer-mode or `make` dies with
    # "No rule to make target 'thunar-marshal.c'". Lock the flag in, and lock in that it is
    # passed to configure AFTER the autogen bootstrap (order matters: autogen writes configure).
    s = pkgbuild.pkgbuild_file_manager()
    # Anchor on the real command lines, not the prose that also mentions these tokens: the
    # autogen bootstrap runs with NOCONFIGURE=1, the configure command opens a `\`-continued
    # block, and the flag is one of that block's indented continuation lines.
    assert "NOCONFIGURE=1 ./autogen.sh\n" in s
    autogen_at = s.index("NOCONFIGURE=1 ./autogen.sh\n")
    configure_at = s.index("./configure \\")
    flag_at = s.index("\n    --enable-maintainer-mode \\")
    assert autogen_at < configure_at < flag_at


def test_file_manager_pkgname_is_file_manager_not_thunar():
    # The package is Azzio's OWN file manager: its pkgname is `file_manager`, NOT `thunar`.
    # (It carries no provides/conflicts/replaces shim -- see the dedicated test below.)
    s = pkgbuild.pkgbuild_file_manager()
    assert "pkgname=file_manager\n" in s
    assert "pkgname=thunar\n" not in s


def test_file_manager_has_no_semver_pkgver():
    # It is our own thing, not a versioned upstream drop-in, so it carries NO semver -- the pkgver
    # is a plain monotonic integer. The old pinned 4.20.9 must be gone, and there is no
    # FILE_MANAGER_VERSION / SOURCE_VERSION constant feeding it anymore.
    s = pkgbuild.pkgbuild_file_manager()
    assert "pkgver=1\n" in s
    assert "4.20.9" not in s
    assert not hasattr(pkgbuild, "FILE_MANAGER_VERSION")
    from packages import file_manager as fm
    assert not hasattr(fm, "SOURCE_VERSION")


def test_file_manager_has_no_thunar_shim():
    # The provides/conflicts/replaces=('thunar') shim is GONE. It existed only to satisfy the two
    # Xfce plugins that `depend=('thunar')` (thunar-volman, thunar-archive-plugin) and to fence off
    # stock extra/thunar; both plugins were dropped from the manifest, so nothing depends on, names,
    # or pulls `thunar` anymore and the shim serves no one. The package name is simply `file_manager`.
    s = pkgbuild.pkgbuild_file_manager()
    assert "provides=('thunar')" not in s
    assert "conflicts=('thunar')" not in s
    assert "replaces=('thunar')" not in s


def test_recipe_dirs_same_in_both_tiers():
    # The file_manager PKGBUILD is the only companion, and it does not change
    # with --full-compile. The AutoConfig override ships as a home file.
    assert dict(pkgbuild.recipe_dirs(False)) == dict(pkgbuild.recipe_dirs(True))
    files = dict(pkgbuild.recipe_dirs(False))["file_manager"]
    assert set(files) == {"PKGBUILD"}
    assert "librewolf.overrides.cfg" not in files
