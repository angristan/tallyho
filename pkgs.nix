let
  pkgs =
    import
      (builtins.fetchTarball {
        url = "https://github.com/NixOS/nixpkgs/archive/ec88a98cc3b4457f3446fdb44804beeca62323fe.tar.gz";
        sha256 = "sha256-POcJ0PII1Uv3/2ZMtRbUWBACx3fUUkRepHOlKO0uwfU=";
      })
      {
        config = { };
        overlays = [ ];
      };
  blood = import ./nix/blood.nix { inherit pkgs; };
in
pkgs
// {
  inherit blood;
  # Apply the same toolchain and CPU baseline to tests, native helpers
  # and the target executable. Blood 0.0.30 needs macOS 15 or newer.
  bloodBuild = {
    nativeBuildInputs = [ blood ];
    BLOOD_CALLS = "off";
    BLOOD_DIRECT_LD = "0";
    BLOOD_OFFLINE = "1";
    BLOOD_TOOLCHAIN = "local";
    BLOOD_CPU = "generic";
  }
  // pkgs.lib.optionalAttrs pkgs.stdenv.hostPlatform.isDarwin {
    buildInputs = [
      pkgs.apple-sdk_15
      (pkgs.darwinMinVersionHook "15.0")
    ];
  };
}
