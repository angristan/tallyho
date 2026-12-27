# Build the same benchmark with the host libc and the static Linux toolchain.
# Use src to compare another checkout under this compiler and CPU baseline.
# The optional comparison drivers always come from the current checkout.
{ src ? ./., driver ? null }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs; };
  workspace = import ./nix/workspace.nix { inherit pkgs src driver; };
  name = if driver == null then "bench" else driver;
in
assert pkgs.stdenv.hostPlatform.isLinux;
assert builtins.elem driver [ null "ranked" "changes" "updates" "foreground" "contention" "allocations" "ann_exact" ];
pkgs.runCommand "tallyho-${name}" (pkgs.bloodBuild // { BLOOD_LTO = "off"; }) ''
  ${workspace}
  ${import ./nix/notices.nix { inherit pkgs; }}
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
