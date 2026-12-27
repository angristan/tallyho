{ target ? null, opt ? "3", withBench ? false }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs target opt; };
  workspace = import ./nix/workspace.nix { inherit pkgs withBench; src = ./.; };
in
pkgs.runCommand "tallyho" pkgs.bloodBuild ''
  ${workspace}
  ${import ./nix/notices.nix { inherit pkgs; }}
  blood test tallyho/*_tests.blood ${pkgs.lib.optionalString withBench "bench/*_tests.blood"}
  blood check tallyho cli ${pkgs.lib.optionalString withBench "bench"}
  blood lint tallyho cli ${pkgs.lib.optionalString withBench "bench"}
  ${build "th.main" "$out/bin/th"}
  ${pkgs.lib.optionalString withBench ''
    blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
  ''}
''
