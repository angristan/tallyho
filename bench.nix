# Build the same benchmark with the host libc and the static Linux toolchain.
# Use src to compare another checkout under this compiler and CPU baseline.
# The optional comparison drivers always come from the current checkout.
{ src ? ./., driver ? null }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs; };
  name = if driver == null then "bench" else driver;
in
assert pkgs.stdenv.hostPlatform.isLinux;
assert builtins.elem driver [ null "ranked" "changes" "updates" "foreground" "contention" "allocations" "ann_exact" ];
pkgs.runCommand "tallyho-${name}" (pkgs.bloodBuild // { BLOOD_LTO = "off"; }) ''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src/pkg
  cd src
  cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/
  cp -r ${src + "/tallyho"} tallyho
  cp -r ${src + "/cli"} cli
  ${if driver == null then ''
    cp -r ${src + "/bench"} bench
  '' else ''
    mkdir bench
    cp ${src + "/bench/package.blood"} bench/package.blood
    cp ${./tests + "/${driver}.blood"} bench/main.blood
    ${pkgs.lib.optionalString (builtins.elem driver [ "contention" "allocations" ]) ''
      cp ${./tests/query_input.blood} bench/query_input.blood
    ''}
  ''}
  cp ${src + "/workspace.blood"} workspace.blood
  blood --version
  ${pkgs.lib.optionalString (driver != null) ''
    blood check bench
    blood lint bench
  ''}
  ${pkgs.lib.optionalString (builtins.elem driver [ "updates" "foreground" "contention" "allocations" ]) ''
    ${pkgs.lib.optionalString (driver == "contention") "export BLOOD_THREADS=4"}
    blood test --release bench/main.blood
  ''}
  blood build --release --opt 3 measure.main -o "$out/bin/${if driver == null then "bench-th" else name}"
  ${build "measure.main" "$out/bin/${name}-static"}
''
