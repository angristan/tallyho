# Native checks, CLI builds and optional comparison drivers use the same
# compiler sources. A comparison can use an older engine with today's driver.
{ pkgs, src, withBench ? true, driver ? null }:
let
  inherit (pkgs.lib) optionalString;
  lock = src + "/package.lock";
  # A fetched source may not exist until build time. In that case seed the
  # cache from this checkout; Blood still checks the supplied source's lock.
  fetched = builtins.hasContext (toString src);
  deps = import ./deps.nix { inherit pkgs; src = if fetched then ../. else src; };

  packages = locked:
    let localDeps = optionalString (!locked) '', "pkg/regex", "pkg/verify"'';
    in (if locked then ''
      cp ${lock} package.lock
      export BLOOD_PKG_CACHE=$TMPDIR/packages
      cp -r ${deps} "$BLOOD_PKG_CACHE"
      chmod -R u+w "$BLOOD_PKG_CACHE"
    '' else ''
      mkdir pkg
      cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/
    '') + optionalString (!withBench) ''
      echo 'Workspace { members: ["tallyho", "cli"${localDeps}] }' > workspace.blood
    '';
in
assert driver == null || withBench;
''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src
  cd src
  ${if fetched then ''
    if [ -f ${lock} ]; then
      ${packages true}
    else
      ${packages false}
    fi
  '' else packages (builtins.pathExists lock)}
  cp -r ${src + "/tallyho"} tallyho
  cp -r ${src + "/cli"} cli
  ${optionalString withBench ''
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
