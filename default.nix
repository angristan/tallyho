{ target ? null, opt ? "3", withBench ? false }:
let
  pkgs = import ./pkgs.nix;
  build = import ./nix/target.nix { inherit pkgs target opt; };
  workspace = import ./nix/workspace.nix { inherit pkgs withBench; src = ./.; };
  packages = "tallyho cli" + pkgs.lib.optionalString withBench " bench";
  prepare = ''
    ${workspace}
    ${import ./nix/notices.nix { inherit pkgs; }}
  '';
  # blood-nix pins Clang. Load its LLVM library in-process to avoid spawning Clang per object.
  tests = pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
    libllvm=$(realpath -e ${pkgs.llvmPackages.llvm.lib}/lib/libLLVM.so)
    BLOOD_TEST_CC=libllvm BLOOD_LIBLLVM="$libllvm" \
  '' + ''
    blood test tallyho/ ${pkgs.lib.optionalString withBench "bench/"}
  '';
  checks = ''
    blood check ${packages}
    blood lint ${packages}
  '';
  cli = build "th.main" "$out/bin/th";
  benchmark = pkgs.lib.optionalString withBench ''
    blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
  '';
  binaries = checks + ''
    ${cli}
    ${benchmark}
  '';
  run = name: commands: pkgs.runCommand name pkgs.bloodBuild (prepare + commands);
in
# Local builds share one workspace. CI can build the CLI and benchmark driver independently.
(run "tallyho" (tests + binaries)) // {
  tests = run "tallyho-tests" tests;
  binaries = run "tallyho-binaries" binaries;
  cli = run "tallyho-cli" cli;
  checks = run "tallyho-checks" (checks + benchmark);
}
