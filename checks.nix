let
  pkgs = import ./pkgs.nix;
  app = import ./default.nix { withBench = true; };
  quickstart = import ./examples/quickstart;
  check = cli: pkgs.runCommand "tallyho-integration" {
    nativeBuildInputs = [ pkgs.python3 ];
  } ''
    export HOME=$TMPDIR/home
    mkdir -p "$HOME" "$TMPDIR/quickstart"
    TMPDIR="$TMPDIR/quickstart" ${quickstart}/bin/quickstart > quickstart.out
    diff -u ${./examples/quickstart/expected.txt} quickstart.out
    rmdir "$TMPDIR/quickstart"
    python3 -ISB ${./tests/oracle.py} "${cli}/bin/th"
    python3 -ISB ${./tests/expressions.py} "${cli}/bin/th"
    python3 -ISB ${./tests/recovery.py} "${cli}/bin/th"
    python3 -ISB ${./tests/cli_tools.py} "${cli}/bin/th"
    touch "$out"
  '';
in
(check app) // {
  inherit (app) tests;
  integration = check app.binaries;

  # Only the CLI is needed by the integration tests.
  ci = {
    inherit (app) tests checks;
    integration = check app.cli;
  };
}
