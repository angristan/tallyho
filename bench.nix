# Build the same benchmark with the host libc and the static Linux toolchain.
# Use src to compare another checkout under this compiler and CPU baseline.
{ src ? ./. }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs; };
in
assert pkgs.stdenv.hostPlatform.isLinux;
pkgs.runCommand "tallyho-bench" (pkgs.bloodBuild // { BLOOD_LTO = "off"; }) ''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src/pkg
  cd src
  cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/
  cp -r ${src + "/tallyho"} tallyho
  cp -r ${src + "/cli"} cli
  cp -r ${src + "/bench"} bench
  cp ${src + "/workspace.blood"} workspace.blood
  blood --version
  blood build --release --opt 3 measure.main -o "$out/bin/bench-th"
  ${build "measure.main" "$out/bin/bench-static"}
''
