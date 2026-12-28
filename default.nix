{
  target ? null,
  opt ? "3",
  withBench ? false,
}:
let
  pkgs = import ./pkgs.nix;
  inherit (pkgs.lib) optionalString;
  build = import ./nix/target.nix { inherit pkgs target opt; };
  workspace = import ./nix/workspace.nix {
    inherit pkgs withBench;
    src = ./.;
  };
  packages = "tallyho cli" + optionalString withBench " bench";
  prepare = ''
    ${workspace}
    ${import ./nix/notices.nix { inherit pkgs; }}
  '';
  # Load LLVM in-process to avoid spawning the pinned Clang for every test object.
  tests =
    optionalString pkgs.stdenv.hostPlatform.isLinux ''
      libllvm=$(realpath -e ${pkgs.llvmPackages.llvm.lib}/lib/libLLVM.so)
      BLOOD_TEST_CC=libllvm BLOOD_LIBLLVM="$libllvm" \
    ''
    + ''
      blood test tallyho/ ${optionalString withBench "bench/"}
    '';
  checks = ''
    blood check ${packages}
    blood lint ${packages}
  '';
  cli = build "th.main" "$out/bin/th";
  benchmark = optionalString withBench ''
    blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
  '';
  binaries = checks + ''
    ${cli}
    ${benchmark}
  '';

  # CI builds the CLI and benchmark driver independently.
  run = name: commands: pkgs.runCommand name pkgs.bloodBuild (prepare + commands);
  passthru = {
    tests = run "tallyho-tests" tests;
    binaries = run "tallyho-binaries" binaries;
    cli = run "tallyho-cli" cli;
    checks = run "tallyho-checks" (checks + benchmark);
  };
in
# Share one workspace for the full local build.
pkgs.runCommand "tallyho" (pkgs.bloodBuild // { inherit passthru; }) (prepare + tests + binaries)
