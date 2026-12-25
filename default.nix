let
  pkgs = import ./pkgs.nix;
in
pkgs.runCommand "tallyho" {
  nativeBuildInputs = [ pkgs.blood ];
  BLOOD_CALLS = "off";
  BLOOD_DIRECT_LD = "0";
  BLOOD_OFFLINE = "1";
  BLOOD_TOOLCHAIN = "local";
} ''
  export HOME=$TMPDIR/home BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" cli tallyho bench pkg
  cp -r ${pkgs.blood.src}/pkg/{regex,verify} pkg/
  cp ${./workspace.blood} workspace.blood
  cp ${./bench}/*.blood bench/
  cp ${./cli}/*.blood cli/
  cp ${./tallyho}/*.blood tallyho/
  install -Dm644 ${./THIRD_PARTY_NOTICES.md} "$out/share/doc/tallyho/THIRD_PARTY_NOTICES.md"
  blood test tallyho/*_tests.blood bench/*_tests.blood
  blood check tallyho cli bench
  blood lint tallyho cli bench
  blood build --release --opt 3 th.main -o "$out/bin/th"
  blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
''
