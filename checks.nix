let
  pkgs = import ./pkgs.nix;
  linuxX64 = pkgs.stdenv.hostPlatform.system == "x86_64-linux";
  app = import ./default.nix { withBench = true; };
  quickstart = import ./examples/quickstart;
  checkQuickstart = ''
    mkdir -p "$HOME" "$TMPDIR/quickstart"
    TMPDIR="$TMPDIR/quickstart" ${quickstart}/bin/quickstart > quickstart.out
    diff -u ${./examples/quickstart/expected.txt} quickstart.out
    rmdir "$TMPDIR/quickstart"
  '';
  check = { cli, withQuickstart ? true }: pkgs.runCommand "tallyho-integration" {
    nativeBuildInputs = [ pkgs.python3 ];
  } (''
    export HOME=$TMPDIR/home
  '' + (if withQuickstart then checkQuickstart else ''
    mkdir -p "$HOME"
  '') + ''
    python3 -ISB ${./tests/oracle.py} "${cli}/bin/th"
    python3 -ISB ${./tests/expressions.py} "${cli}/bin/th"
    python3 -ISB ${./tests/recovery.py} "${cli}/bin/th"
    python3 -ISB ${./tests/cli_tools.py} "${cli}/bin/th"
    touch "$out"
  '');
in
(check { cli = app; }) // {
  inherit (app) tests;
  integration = check { cli = app.binaries; };

  ci = {
    # CI starts with an empty workspace cache. Blood 0.0.25's cold mode links
    # one test binary per package, avoiding repeated compilation per directory.
    tests = app.tests.overrideAttrs (pkgs.lib.optionalAttrs linuxX64 {
      BLOOD_QUERY_V2_COLD = "1";
    });

    # The standalone example can build in parallel with the static CLI.
    integration = check { cli = app.cli; withQuickstart = false; };
    checks = app.checks.overrideAttrs (prev: {
      buildCommand = prev.buildCommand + checkQuickstart;
    });
  };
}
