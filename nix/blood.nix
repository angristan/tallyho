{ pkgs }:
let
  # grisetio/blood-nix, Blood 0.0.30. Use the project's nixpkgs for native tools.
  bloodNix = builtins.fetchTarball {
    url = "https://codeload.github.com/grisetio/blood-nix/tar.gz/82264fca885bc695f2dcfacbdfcfebef2db07d31";
    sha256 = "sha256-jQdJH9CNrc8GHK0+EyHDFTrs3yAYjMIsMegnKlPcOo0=";
  };
  inherit (import bloodNix { inherit pkgs; }) blood;
in
assert blood.version == "0.0.30";
# Linux reseals the standard library with the packaged compiler at build
# time. Keep that invocation offline, just like the application build.
blood.override {
  callPackage =
    path: args:
    let
      package = pkgs.callPackage path args;
    in
    if baseNameOf path == "unwrapped.nix" then
      package.overrideAttrs (
        old:
        {
          BLOOD_OFFLINE = "1";
          preInstall = "export BLOOD_JOBS=$NIX_BUILD_CORES";
        }
        // pkgs.lib.optionalAttrs (pkgs.stdenv.hostPlatform.system == "aarch64-linux") {
          # Verify the patched compiler before it rebuilds the standard library.
          installPhase =
            let
              patch = ''autoPatchelf "$libexec/blood" "$libexec/blood-dev"'';
            in
            assert pkgs.lib.hasInfix patch old.installPhase;
            pkgs.lib.replaceString patch ''
              ${patch}
              (cd "$libexec" && sha256sum --check --strict ${./blood-arm64.sha256})
            '' old.installPhase;
        }
      )
    else
      package;
}
