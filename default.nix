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
  binaries = ''
    blood check ${packages}
    blood lint ${packages}
    ${build "th.main" "$out/bin/th"}
    ${pkgs.lib.optionalString withBench ''
      blood build --release --opt 3 measure.main -o "$TMPDIR/bench-th"
    ''}
  '';
  run = name: commands: pkgs.runCommand name pkgs.bloodBuild (prepare + commands);
in
# One workspace locally; CI can run the same commands on two runners.
(run "tallyho" (tests + binaries)) // {
  tests = run "tallyho-tests" tests;
  binaries = run "tallyho-binaries" binaries;
}
