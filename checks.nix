let
  pkgs = import ./pkgs.nix;
  app = import ./default.nix { withBench = true; };
  quickstart = import ./examples/quickstart;
in
pkgs.runCommand "tallyho-integration" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  export HOME=$TMPDIR/home
  mkdir -p "$HOME" "$TMPDIR/quickstart"
  TMPDIR="$TMPDIR/quickstart" ${quickstart}/bin/quickstart > quickstart.out
  diff -u ${./examples/quickstart/expected.txt} quickstart.out
  rmdir "$TMPDIR/quickstart"
  python3 -ISB ${./tests/oracle.py} "${app}/bin/th"
  python3 -ISB ${./tests/expressions.py} "${app}/bin/th"
  python3 -ISB ${./tests/recovery.py} "${app}/bin/th"
  python3 -ISB ${./tests/cli_tools.py} "${app}/bin/th"
  touch "$out"
''
