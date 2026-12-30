{ sources }:
let
  pkgs = import ../pkgs.nix;
  current = (import ../default.nix { withBench = true; }).cli;
  old = name: import ./migration.nix { src = /. + "${sources}/${name}"; };
in
pkgs.runCommand "tallyho-compatibility" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  export HOME=$TMPDIR/home
  mkdir -p "$HOME"
  python3 -ISB ${./migration.py} ${current}/bin/th \
    --previous ${old "previous"}/bin/th --ordered ${old "ordered"}/bin/th
  python3 -ISB ${./cross_platform.py} ${current}/bin/th ${current}/bin/th \
    --previous-07 ${old "v07"}/bin/th --previous-09 ${old "v09"}/bin/th \
    --previous-010 ${old "v010"}/bin/th
  touch "$out"
''
