let
  pkgs = import ../../pkgs.nix;
  deps = import ../../nix/deps.nix { inherit pkgs; };
  attrs =
    finalAttrs:
    pkgs.bloodBuild
    // {
      nativeBuildInputs = pkgs.bloodBuild.nativeBuildInputs ++ [
        pkgs.git
        pkgs.b3sum
      ];
      passthru.tests.output = pkgs.runCommand "tallyho-quickstart-check" { } ''
        # Both copyable examples must pin the same full Git revision.
        grep -Ex 'rev=[0-9a-f]{40}' ${../../README.md} > root.rev
        grep -Ex 'rev=[0-9a-f]{40}' ${./README.md} > quickstart.rev
        diff -u root.rev quickstart.rev

        export HOME=$TMPDIR/home
        mkdir -p "$HOME" "$TMPDIR/quickstart"
        TMPDIR="$TMPDIR/quickstart" ${finalAttrs.finalPackage}/bin/quickstart > quickstart.out
        diff -u ${./expected.txt} quickstart.out
        rmdir "$TMPDIR/quickstart"
        touch "$out"
      '';
    };
in
pkgs.runCommand "tallyho-quickstart" attrs ''
  export HOME=$TMPDIR/home BLOOD_CACHE_DIR=$TMPDIR/cache BLOOD_JOBS=$NIX_BUILD_CORES
  export BLOOD_PKG_CACHE=$TMPDIR/packages
  mkdir -p "$HOME" "$out/bin"
  cp -r ${deps} "$BLOOD_PKG_CACHE"
  chmod -R u+w "$BLOOD_PKG_CACHE"

  # Exercise the Git install offline, including changes that aren't on GitHub yet.
  # Only the library is in the mirror, so it can't rely on workspace siblings.
  git init -q repo
  cp -r ${../../tallyho} repo/tallyho
  git -C repo add tallyho
  export GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z
  git -C repo -c user.name=Tallyho -c user.email=test@example.invalid commit -qm 'Quickstart'
  rev=$(git -C repo rev-parse HEAD)
  key=$(printf %s https://github.com/angristan/tallyho.git | b3sum --derive-key blood.pkg.git-mirror.v1 --no-names)
  git clone -q --bare repo "$BLOOD_PKG_CACHE/git/$key.git"

  cp -r --no-preserve=mode ${./app} app
  cd app
  install -m644 ${../../package.lock} package.lock
  blood pkg add "github:angristan/tallyho@$rev" --path tallyho --caps Fs,Scheduler --offline
  blood --frozen build --dev quickstart.main -o "$out/bin/quickstart"
  ${import ../../nix/notices.nix { inherit pkgs; }}
''
