{ pkgs }:
let
  # grisetio/blood-nix v0.5.0. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/57c3a3ced87622d27cf8a864cbf43902edcd36b0";
    sha256 = "sha256-yKGHwfAtg4+3jA3icQUKK/0+Y4U72A2MZr6OiSrmquc=";
  };
  inherit (import bloodNix { inherit pkgs; }) blood;
in
assert blood.version == "0.0.24";
# Linux reseals the standard library with the packaged compiler at build
# time. Keep that invocation offline, just like the application build.
blood.override {
  callPackage = path: args:
    let package = pkgs.callPackage path args;
    in if baseNameOf path == "unwrapped.nix" then
      package.overrideAttrs {
        BLOOD_OFFLINE = "1";
        BLOOD_DAEMON = "0";
        preInstall = "export BLOOD_JOBS=$NIX_BUILD_CORES";
      }
    else package;
}
