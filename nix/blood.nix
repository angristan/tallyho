{ pkgs }:
let
  # grisetio/blood-nix, Blood 0.0.28. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/f4be4e1a9e4cd33d650528ee950029fcf42f47b3";
    sha256 = "sha256-9czbcoJ07fh3nOBcK2E16pr87hH6tRq2kDvuRuf8ji4=";
  };
  inherit (import bloodNix { inherit pkgs; }) blood;
in
assert blood.version == "0.0.28";
# Linux reseals the standard library with the packaged compiler at build
# time. Keep that invocation offline, just like the application build.
blood.override {
  callPackage =
    path: args:
    let
      package = pkgs.callPackage path args;
    in
    if baseNameOf path == "unwrapped.nix" then
      package.overrideAttrs {
        BLOOD_OFFLINE = "1";
        preInstall = "export BLOOD_JOBS=$NIX_BUILD_CORES";
      }
    else
      package;
}
