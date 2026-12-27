# Native checks, CLI builds and optional comparison drivers use the same
# compiler sources. A comparison can use an older engine with today's driver.
{ pkgs, src, withBench ? true, driver ? null }:
let
  inherit (pkgs.lib) optionalString;
in
assert driver == null || withBench;
''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src/pkg
  cd src
  cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/
  cp -r ${src + "/tallyho"} tallyho
  cp -r ${src + "/cli"} cli
  ${if !withBench then ''
    echo 'Workspace { members: ["tallyho", "cli", "pkg/regex", "pkg/verify"] }' > workspace.blood
  '' else ''
    cp ${src + "/workspace.blood"} workspace.blood
    ${if driver == null then ''
      cp -r ${src + "/bench"} bench
    '' else ''
      mkdir bench
      cp ${src + "/bench/package.blood"} bench/package.blood
      cp ${../tests + "/${driver}.blood"} bench/main.blood
      ${optionalString (builtins.elem driver [ "contention" "allocations" ]) ''
        cp ${../tests/query_input.blood} bench/query_input.blood
      ''}
    ''}
  ''}
  blood --version
''
