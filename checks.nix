let
  pkgs = import ./pkgs.nix;
  linuxX64 = pkgs.stdenv.hostPlatform.system == "x86_64-linux";
  app = import ./default.nix { withBench = true; };
  quickstart = import ./examples/quickstart;

  integration =
    cli:
    pkgs.runCommand "tallyho-integration"
      {
        nativeBuildInputs = [ pkgs.python3 ];
      }
      ''
        export HOME=$TMPDIR/home
        mkdir -p "$HOME"
        python3 -ISB ${./tests/oracle.py} "${cli}/bin/th"
        python3 -ISB ${./tests/expressions.py} "${cli}/bin/th"
        python3 -ISB ${./tests/recovery.py} "${cli}/bin/th"
        python3 -ISB ${./tests/cli_tools.py} "${cli}/bin/th"
        touch "$out"
      '';

  # Let Nix schedule the two checks independently and keep the original output.
  withQuickstart =
    {
      check,
      passthru ? { },
    }:
    pkgs.runCommandLocal "${check.name}-with-quickstart" { inherit passthru; } ''
      test -f ${quickstart.tests.output}
      cp -R ${check} "$out"
    '';
in
withQuickstart {
  check = integration app;
  passthru = {
    inherit (app) tests;
    integration = withQuickstart { check = integration app.binaries; };

    ci = {
      # CI starts with an empty workspace cache. Blood 0.0.30's cold mode links
      # one test binary per package, avoiding repeated compilation per directory.
      tests = app.tests.overrideAttrs (
        pkgs.lib.optionalAttrs linuxX64 {
          BLOOD_QUERY_V2_COLD = "1";
        }
      );

      integration = integration app.cli;
      checks = withQuickstart { check = app.checks; };
    };
  };
}
