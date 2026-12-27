{ pkgs }:
let
  # grisetio/blood-nix 1184c384. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/1184c3845963ff726629aad6be5c1450281bcdb1";
    sha256 = "sha256-U0SY7S+vusGvlsFKnB8NnCu0dQIa5NtPj1oMFs5IuFg=";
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
