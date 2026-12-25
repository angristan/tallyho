{ pkgs }:
let
  # grisetio/blood-nix v0.4.1. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/2fc168fc7611d011ecacc20c7e6a6d3ed063c89d";
    sha256 = "sha256-rFxUX2vnhxBxir5emSfFzsl7OulWr1fCm47GN60twWY=";
  };
  inherit (import bloodNix { inherit pkgs; }) blood;
in
assert blood.version == "0.0.23";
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
