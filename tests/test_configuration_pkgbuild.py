"""pkgbuild -- the Azzio-authored package recipes.

These PKGBUILDs are Python f-strings emitted to disk and then fed verbatim to
makepkg. Two failure modes here are silent and expensive:

  1. A wrong version literal. LibreWolf has TWO version strings that look almost
     identical -- the upstream tag "153.0.1-1" (used to build the download URL and
     the source filename) and the pacman-legal pkgver "153.0.1.1" (the '-' is a
     pkgrel separator, illegal in pkgver). Swap them and makepkg either 404s the
     download or rejects the version; nothing in Python catches it because both
     are valid strings.

  2. A broken sha256sums / SKIP alignment. makepkg matches each checksum to the
     corresponding source() entry by position. The repackage tier has one real
     hash + three 'SKIP's (tarball hashed, .sig GPG-checked, two local files);
     the from-source tier has three 'SKIP's and no pinned hash at all. An
     off-by-one in that tuple makes makepkg verify the wrong file.

  3. f-string brace-doubling. Every literal shell brace in these recipes is
     written '{{'/'}}' so the f-string collapses it to a single '{'/'}'. A
     missed doubling leaks a stray brace (or an f-string ValueError at import).
     These tests assert no '{{'/'}}' survives into the emitted text.

  4. Tier dispatch. recipe_dirs(full_compile) decides which recipes are emitted:
     BOTH tiers build file_manager and librewolf. The DEFAULT tier repackages
     librewolf; --full-compile swaps in the from-source librewolf recipe. The set
     of packages is the same in both tiers.

Pure string logic -- no filesystem, no network, no makepkg invoked.
"""

from __future__ import annotations

import re

import pkgbuild


_HEX = re.compile(r"\A[0-9a-fA-F]+\Z")

# --- pinned upstream constants ---------------------------------------------

def test_version_constants_distinct():
    # The two LibreWolf version strings must never be equal: the '-1' tag form
    # and the '.1' pkgver form are used in different, non-interchangeable places.
    assert pkgbuild.LIBREWOLF_VERSION == "153.0.1-1"
    assert pkgbuild.LIBREWOLF_PKGVER == "153.0.1.1"
    assert pkgbuild.LIBREWOLF_VERSION != pkgbuild.LIBREWOLF_PKGVER


def test_pgp_key_is_40_hex_chars():
    # makepkg's validpgpkeys=() needs a full 40-char primary key fingerprint.
    key = pkgbuild.LIBREWOLF_PGP_KEY
    assert len(key) == 40
    assert _HEX.match(key)


def test_sha256_constants_are_64_hex():
    # A sha256 is exactly 32 bytes = 64 hex chars; a wrong length would be a
    # truncated/pasted-over hash that makepkg would reject on every build.
    h = pkgbuild.LIBREWOLF_SHA256
    assert len(h) == 64
    assert _HEX.match(h)


# --- pkgbuild_librewolf (DEFAULT / repackage tier) -------------------------

def test_librewolf_pkgver_field_correct():
    # The pkgver= field must carry the pacman-legal "153.0.1.1", NOT the tag form.
    # _lwver= carries the tag form "153.0.1-1" for URL/filename construction.
    s = pkgbuild.pkgbuild_librewolf()
    assert "pkgver=153.0.1.1" in s
    assert "pkgver=153.0.1-1" not in s
    assert "_lwver=153.0.1-1" in s


def test_librewolf_sha256sums_shape():
    # One real hash then two 'SKIP's: tarball hashed, .sig GPG-checked (SKIP), and the
    # single shipped-in-repo local file .desktop (SKIP). (The AutoConfig override is no
    # longer a source() entry -- it ships as a home file, not a package companion.)
    s = pkgbuild.pkgbuild_librewolf()
    assert (
        "sha256sums=('%s' 'SKIP' 'SKIP')" % pkgbuild.LIBREWOLF_SHA256
    ) in s
    assert s.count("'SKIP'") == 2


def test_librewolf_validpgpkeys_present():
    # The repackage tier GPG-verifies the tarball, so the primary key must be
    # pinned in validpgpkeys=().
    s = pkgbuild.pkgbuild_librewolf()
    assert ("validpgpkeys=('%s')" % pkgbuild.LIBREWOLF_PGP_KEY) in s


def test_librewolf_repackage_has_no_make_fetch():
    # The repackage tier just unpacks the prebuilt tarball; it never runs the
    # bsys6 make targets. Their presence would mean the from-source recipe leaked.
    s = pkgbuild.pkgbuild_librewolf()
    assert "make fetch" not in s
    assert "make build" not in s


def test_librewolf_download_url_uses_tag_version():
    # The download host path and source filename are built from the tag form.
    # Binaries are served from Codeberg's package API (dl.librewolf.net is down).
    s = pkgbuild.pkgbuild_librewolf()
    assert "https://codeberg.org/api/packages/librewolf/generic/librewolf/153.0.1-1" in s
    assert "librewolf-153.0.1-1-linux-x86_64-package.tar.xz" in s


# --- pkgbuild_librewolf_src (FULL / from-source tier) ----------------------

def test_librewolf_src_skips_no_hash():
    # From-source tier pins nothing by sha (bsys6 verifies Firefox itself): both
    # source() entries (the bsys6 git tree + the .desktop) are 'SKIP', the LibreWolf
    # tarball hash never appears, and there is no validpgpkeys line (no .sig download in
    # this path). (The override is no longer a source() entry -- it is a home file.)
    s = pkgbuild.pkgbuild_librewolf_src()
    assert "sha256sums=('SKIP' 'SKIP')" in s
    assert s.count("'SKIP'") == 2
    assert pkgbuild.LIBREWOLF_SHA256 not in s
    assert "validpgpkeys" not in s


def test_librewolf_src_runs_bsys6_make_targets():
    s = pkgbuild.pkgbuild_librewolf_src()
    assert "make fetch" in s
    assert "make build" in s
    assert "make package" in s


def test_librewolf_src_make_build_caps_jobs():
    # `make build` alone lets Firefox's build spawn one job per core and pin the
    # whole machine. It must carry the -j cap fed via AZZIO_JOBS (exported by
    # makepkg), defaulting to 1 when the var is unset.
    s = pkgbuild.pkgbuild_librewolf_src()
    assert 'make build -j"${AZZIO_JOBS:-1}"' in s


def test_librewolf_src_shares_pkgver_and_lwver():
    # The from-source recipe uses the SAME version split as the repackage one.
    s = pkgbuild.pkgbuild_librewolf_src()
    assert "pkgver=153.0.1.1" in s
    assert "_lwver=153.0.1-1" in s


# --- brace-doubling invariant across every generator -----------------------

def test_no_leftover_double_braces():
    # Any surviving '{{' or '}}' means an f-string brace was not properly doubled
    # -- the shell would then see a literal double brace and misbehave. Also
    # confirm a real shell expansion ('${...}') survived, proving the collapse
    # actually happened rather than the string being brace-free by accident.
    for gen in (
        pkgbuild.pkgbuild_librewolf,
        pkgbuild.pkgbuild_librewolf_src,
    ):
        out = gen()
        assert "{{" not in out, gen.__name__
        assert "}}" not in out, gen.__name__
        assert "${" in out, gen.__name__


# --- companion files --------------------------------------------------------

def test_desktop_exec_path_matches_install():
    # The .desktop Exec= and the package()'d binary must point at the SAME path,
    # or the menu entry launches nothing.
    desktop = pkgbuild.librewolf_desktop()
    assert "Exec=/opt/librewolf/librewolf %u" in desktop
    # Cross-check: the repackage PKGBUILD installs the tree at /opt/librewolf and
    # symlinks the same binary.
    pb = pkgbuild.pkgbuild_librewolf()
    assert "/opt/librewolf" in pb
    assert "/opt/librewolf/librewolf" in pb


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
    # The recipe must NOT package the override into /opt anymore (it was never read).
    for pb in (pkgbuild.pkgbuild_librewolf(), pkgbuild.pkgbuild_librewolf_src()):
        assert "/opt/librewolf/librewolf.overrides.cfg" not in pb, (
            "the override must NOT be installed under /opt -- LibreWolf never reads it "
            "there; it ships as a home file via packages/librewolf.emit_plan()"
        )
    # And it is no longer a recipe companion file in either tier.
    for full in (False, True):
        files = dict(pkgbuild.recipe_dirs(full))["librewolf"]
        assert "librewolf.overrides.cfg" not in files


# --- recipe_dirs tier dispatch ---------------------------------------------

def test_recipe_dirs_default_tier():
    # DEFAULT tier: file_manager (vendored source; PKGBUILD is the only text companion),
    # then librewolf repackaged (PKGBUILD + .desktop). The recipe-dir key equals the
    # produced package name so the staleness gate globs file_manager-*.pkg.tar.zst.
    dirs = pkgbuild.recipe_dirs(False)
    names = [name for name, _ in dirs]
    assert names == ["file_manager", "librewolf"]
    assert set(dict(dirs)["file_manager"]) == {"PKGBUILD"}
    files = dict(dirs)["librewolf"]
    # PKGBUILD + the .desktop only. The AutoConfig override is NO LONGER a companion
    # (it ships as a home file at the profile path -- /opt was never read).
    assert set(files) == {"PKGBUILD", "librewolf.desktop"}
    assert "make fetch" not in files["PKGBUILD"]


def test_recipe_dirs_full_tier():
    # FULL tier: same package set; librewolf's PKGBUILD is the from-source recipe.
    dirs = pkgbuild.recipe_dirs(True)
    names = [name for name, _ in dirs]
    assert names == ["file_manager", "librewolf"]
    assert set(dict(dirs)["file_manager"]) == {"PKGBUILD"}
    assert "make fetch" in dict(dirs)["librewolf"]["PKGBUILD"]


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


def test_recipe_dirs_companion_files_shared_across_tiers():
    # The .desktop is the sole companion file now and is identical across tiers. (The
    # AutoConfig override is no longer packaged -- it ships as a home file.)
    default_lw = dict(pkgbuild.recipe_dirs(False))["librewolf"]
    full_lw = dict(pkgbuild.recipe_dirs(True))["librewolf"]
    assert default_lw["librewolf.desktop"] == full_lw["librewolf.desktop"]
    assert default_lw["librewolf.desktop"] == pkgbuild.librewolf_desktop()
    assert "librewolf.overrides.cfg" not in default_lw
    assert "librewolf.overrides.cfg" not in full_lw
