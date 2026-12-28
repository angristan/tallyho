# Use blood-nix's offline package cache without changing how we link the CLI.
# Only the library manifest and the lock file determine its dependencies.
{ pkgs ? import ../pkgs.nix, src ? ../. }:
(pkgs.blood.buildBloodPackage {
  pname = "tallyho";
  version = "unstable";
  src = src + "/tallyho";
  lockFile = src + "/package.lock";
}).bloodDeps
