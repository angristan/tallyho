{ pkgs }:
let
  # grisetio/blood-nix v0.6.0. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/ce933903670d402ed4b2dcd1040fa4c2501c8c09";
    sha256 = "sha256-t3n9tYW7bHJ3ZwA9OkbWI+EG/zG1sIAizRPB30V/Keo=";
  };
  inherit (import bloodNix { inherit pkgs; }) blood;
in
assert blood.version == "0.0.25";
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
