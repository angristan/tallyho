# Include the runtime notices with both the CLI and the optional benchmarks.
{ pkgs }:
''
  doc="$out/share/doc/tallyho"
  install -Dm644 ${../LICENSE} "$doc/LICENSE"
  install -m644 ${../THIRD_PARTY_NOTICES.md} "$doc/THIRD_PARTY_NOTICES.md"
  mkdir -p "$doc/blood"
  install -m644 ${pkgs.blood.source}/{LICENSE,THIRD-PARTY-NOTICES.md,UNICODE-LICENSE.txt} "$doc/blood/"
  ${pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
    install -Dm644 ${../licenses/musl.txt} "$doc/licenses/musl.txt"
    install -m644 ${../licenses/compiler-rt.txt} "$doc/licenses/compiler-rt.txt"
  ''}
''
