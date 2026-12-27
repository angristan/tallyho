let
  pkgs = import ../../pkgs.nix;
in
pkgs.runCommand "tallyho-quickstart" pkgs.bloodBuild ''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  mkdir -p "$HOME" "$out/bin" src/pkg
  cd src

  cp ${./workspace.blood} workspace.blood
  cp -r ${./app} app
  cp -r ${../../tallyho} tallyho
  cp -r ${pkgs.blood.source}/pkg/{regex,verify} pkg/

  blood build --dev quickstart.main -o "$out/bin/quickstart"
  ${import ../../nix/notices.nix { inherit pkgs; }}
''
