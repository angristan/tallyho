# Host tests and helper programs always run with the native toolchain. Only
# the requested executable crosses architectures. Blood selects the ABI.
{ pkgs, target ? null, opt ? "3" }:
let
  inherit (pkgs) lib llvmPackages;
  host = pkgs.stdenv.hostPlatform;
  system = if target == null then host.system else target;
  linux = builtins.elem system [ "x86_64-linux" "aarch64-linux" ];
  arch = builtins.head (lib.splitString "-" system);
  triple = if linux then "${arch}-unknown-linux-musl" else "${arch}-apple-darwin";
  cross = if arch == host.parsed.cpu.name then pkgs.pkgsStatic
    else if arch == "aarch64" then pkgs.pkgsCross.aarch64-multiplatform-musl
    else pkgs.pkgsCross.musl64;
  libc = cross.stdenv.cc.libc;
  runtime = cross.llvmPackages.compiler-rt;
  # The host cc-wrapper adds glibc's startup objects and interpreter. Let
  # Blood validate musl's CRT and use the matching target builtins instead.
  cc = pkgs.writeShellScriptBin "clang" ''
    for flag do
      if [ "$flag" = -static ]; then
        exec ${llvmPackages.clang-unwrapped}/bin/clang \
          --rtlib=compiler-rt -resource-dir=${runtime} \
          -fuse-ld=${llvmPackages.lld}/bin/ld.lld \
          -Wl,--gc-sections,--icf=safe,-s "$@"
      fi
    done
    exec ${llvmPackages.clang-unwrapped}/bin/clang -ffunction-sections -fdata-sections "$@"
  '';
in
assert lib.assertMsg (builtins.elem opt [ "3" "s" "z" ]) "Expected opt=3, s or z";
assert lib.assertMsg (if host.isLinux then linux && builtins.elem host.system [ "x86_64-linux" "aarch64-linux" ] else
  host.system == "aarch64-darwin" && builtins.elem system [ "aarch64-darwin" "x86_64-darwin" ])
  "Build Linux targets on Linux and macOS targets on Apple Silicon with an SDK";
# Blood 0.0.25 includes https://github.com/anomalyco/blood/pull/6212.
# Drop full LTO once x86_64-darwin links and passes the Mach-O checks without it.
entry: output: ''
  (
    export BLOOD_CPU=generic
    ${if linux then ''
      export BLOOD_CC=${cc}/bin/clang BLOOD_MUSL_SYSROOT=${libc}
    '' else ''
      # Use blood-nix's Clang and SDK. Blood 0.0.25 targets macOS 15+.
      export MACOSX_DEPLOYMENT_TARGET=15.0
    ''}
    # Full LTO resolves cross-module subtractions before x86 Mach-O emission.
    blood build --release --opt ${opt} ${lib.optionalString (system == "x86_64-darwin") "--lto full"} \
      --target ${triple} ${entry} -o "${output}"
    ${if linux then ''
      ${llvmPackages.llvm}/bin/llvm-readelf -hlWd "${output}" > "$TMPDIR/elf"
      if grep -Eq 'INTERP|NEEDED|RPATH|RUNPATH' "$TMPDIR/elf"; then
        echo "Expected a self-contained static executable" >&2
        exit 1
      fi
      grep -Eq 'Machine:.*${if arch == "aarch64" then "AArch64" else "X86-64"}' "$TMPDIR/elf"
    '' else ''
      ${llvmPackages.llvm}/bin/llvm-readobj --file-headers --macho-version-min "${output}" > "$TMPDIR/macho"
      grep -q '^Format: Mach-O ' "$TMPDIR/macho"
      grep -qx 'Arch: ${arch}' "$TMPDIR/macho"
      grep -q 'FileType: .* (0x2)' "$TMPDIR/macho"
      grep -q 'Platform: macos' "$TMPDIR/macho"
      grep -Eq '^[[:space:]]+Version: 15\.0(\.0)?$' "$TMPDIR/macho"
    ''}
  )
''
