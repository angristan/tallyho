let
  pkgs = import ./pkgs.nix;
  app = import ./default.nix { withBench = true; };
in
pkgs.runCommand "tallyho-integration" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  export HOME=$TMPDIR/home
  mkdir -p "$HOME"
  python3 -ISB ${./tests/oracle.py} "${app}/bin/th"
  python3 -ISB ${./tests/expressions.py} "${app}/bin/th"
  python3 -ISB ${./tests/recovery.py} "${app}/bin/th"
  python3 -ISB ${./tests/cli_tools.py} "${app}/bin/th"
  touch "$out"
''
