{ target ? null, opt ? "3" }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs target opt; };
in
pkgs.runCommand "tallyho" pkgs.bloodBuild ''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src/{cli,tallyho,bench,pkg}
  cd src
  cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/
  cp ${./workspace.blood} workspace.blood
  cp ${./bench}/*.blood bench/
  cp ${./cli}/*.blood cli/
  cp ${./tallyho}/*.blood tallyho/
  install -Dm644 ${./THIRD_PARTY_NOTICES.md} "$out/share/doc/tallyho/THIRD_PARTY_NOTICES.md"
  blood --version
  blood test tallyho/*_tests.blood bench/*_tests.blood
  blood check tallyho cli bench
  blood lint tallyho cli bench
  ${build "th.main" "$out/bin/th"}
  blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
''
