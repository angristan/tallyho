# Build the pre-0.11 CLIs from docs/compatibility.md with today's compiler.
# Only adapt nested map mutations rejected by Blood 0.0.28's view checks.
# Drop the substitutions when all unpatched writers build and pass migration
# on the Blood pin: https://github.com/anomalyco/blood/issues/10742
{ src }:
let
  pkgs = import ../pkgs.nix;
  workspace = import ../nix/workspace.nix {
    inherit pkgs src;
    withBench = false;
  };
in
pkgs.runCommand "tallyho-migration-writer" pkgs.bloodBuild ''
  ${workspace}
  chmod u+w tallyho tallyho/{exact_score,json_scoring}.blood
  substituteInPlace tallyho/exact_score.blood \
    --replace-fail 'stats[slot].frequency.insert("", df)' 'stats[slot].frequency.insert_str_view("", df)'
  substituteInPlace tallyho/json_scoring.blood \
    --replace-fail 'stats[slot].json_weights.insert(clause.json_ordinal, weight)' \
      'record_weight(mut stats[slot], clause.json_ordinal, move weight)'
  cat >> tallyho/json_scoring.blood <<'BLOOD'

  priv fn record_weight(mut stats: FieldStats, ordinal: u64, move weight: Weight) {
      stats.json_weights.insert(ordinal, move weight)
  }
  BLOOD
  # 0.9 and 0.10 also intern tag values through a borrowed map entry.
  if grep -Fq 'col[slot].dictionary.ensure(' tallyho/columns.blood; then
    chmod u+w tallyho/columns.blood
    substituteInPlace tallyho/columns.blood \
      --replace-fail 'col[slot].dictionary.ensure(std.mem.take(mut tag.value), std.u64.MAX)' \
        'intern_tag(mut col[slot], std.mem.take(mut tag.value))'
    cat >> tallyho/columns.blood <<'BLOOD'

  priv fn intern_tag(mut col: TagColumn, move value: str) -> u64 {
      col.dictionary.ensure(move value, std.u64.MAX)
  }
  BLOOD
  fi
  blood build --dev th.main -o "$out/bin/th"
''
