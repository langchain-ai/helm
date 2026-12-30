#!/usr/bin/env bash
# Fails when charts/langsmith and charts/langsmith-sandbox would ship different
# LangSmith releases: their appVersions differ, the runtime chart pins its image
# tag, or the langsmith chart's sandbox-host tag is not its appVersion. Also checks
# that both charts are on the same minor line, that the line is the release train
# of their appVersion (a release-candidate chart may lead it by one train), and that
# charts/langsmith depends on charts/langsmith-sandbox, whose templates render the
# same-cluster runtime, with the range for that line.
# Usage: check-sandbox-chart-pairing.sh [repository root]
set -euo pipefail

root="${1:-.}"
main_chart="$root/charts/langsmith"
runtime_chart="$root/charts/langsmith-sandbox"

if [[ ! -f "$runtime_chart/Chart.yaml" ]]; then
  echo "No langsmith-sandbox chart; nothing to check."
  exit 0
fi

app_version() {
  sed -n -E 's/^appVersion:[[:space:]]*"?([^"[:space:]]+)"?[[:space:]]*$/\1/p' "$1/Chart.yaml"
}

# Prints the value of the first `tag:` inside the two-space-indented block `key:`
# of a chart's values.yaml (for example images.sandboxHostImage), without quotes.
image_tag() {
  awk -v key="  $2:" '
    $0 == key { found = 1; next }
    found && /^  [^ #]/ { exit }
    found && /^    tag:/ { sub(/^    tag:[[:space:]]*/, ""); gsub(/"/, ""); print; exit }
  ' "$1/values.yaml"
}

main_app="$(app_version "$main_chart")"
runtime_app="$(app_version "$runtime_chart")"
runtime_tag="$(image_tag "$runtime_chart" sandboxHostImage)"
main_tag="$(image_tag "$main_chart" sandboxHostImage)"
status=0

if [[ -z "$main_app" || "$main_app" != "$runtime_app" ]]; then
  echo "::error::appVersion mismatch: charts/langsmith has '$main_app', charts/langsmith-sandbox has '$runtime_app'. Both charts must ship the same LangSmith release."
  status=1
fi
if [[ -n "$runtime_tag" ]]; then
  echo "::error::charts/langsmith-sandbox images.sandboxHostImage.tag must be empty so the image follows the chart appVersion (found '$runtime_tag')."
  status=1
fi
if [[ "$main_tag" != "$main_app" ]]; then
  echo "::error::charts/langsmith images.sandboxHostImage.tag ('$main_tag') must equal the chart appVersion ('$main_app')."
  status=1
fi
chart_version() {
  sed -n -E 's/^version:[[:space:]]*"?([^"[:space:]]+)"?[[:space:]]*$/\1/p' "$1/Chart.yaml"
}
runtime_version="$(chart_version "$runtime_chart")"
runtime_minor="${runtime_version%%-*}"
IFS=. read -r runtime_x runtime_y _ <<<"$runtime_minor"
main_version="$(chart_version "$main_chart")"
main_minor="${main_version%%-*}"
IFS=. read -r main_x main_y _ <<<"$main_minor"
# Each stable line releases both charts at X.Y.Z, so the runtime chart must be on
# the langsmith chart's minor line, or its versions would collide with that
# line's stable releases.
if [[ "$runtime_x.$runtime_y" != "$main_x.$main_y" ]]; then
  echo "::error::charts/langsmith-sandbox version '$runtime_version' must be on the langsmith chart's $main_x.$main_y line (charts/langsmith is '$main_version')."
  status=1
fi
# The chart line (X.Y) must name the LangSmith release train (X.Y of appVersion)
# it ships, the train the control plane's runtime-skew warning compares. A stable
# chart (X.Y.Z) ships its own line's train. A release-candidate chart (X.Y.Z-rc.N)
# may lead by one train: main moves to the next line when the current train's
# stable branch is cut, before the next train's first release reaches the chart.
if [[ "$main_app" =~ ^([0-9]+)\.([0-9]+)\.[0-9]+(rc[1-9][0-9]*)?$ ]]; then
  app_x="${BASH_REMATCH[1]}"
  app_y="${BASH_REMATCH[2]}"
  next_train="$app_x.$((10#$app_y + 1))"
  allowed_lines="$app_x.$app_y"
  if [[ "$main_version" == *-* ]]; then
    allowed_lines="$app_x.$app_y or $next_train"
  fi
  if [[ "$main_x.$main_y" != "$app_x.$app_y" &&
        ! ("$main_version" == *-* && "$main_x.$main_y" == "$next_train") ]]; then
    hint=""
    if (( 10#$main_x < 10#$app_x || (10#$main_x == 10#$app_x && 10#$main_y < 10#$app_y) )); then
      hint=" To move to the $app_x.$app_y line, set both charts to $app_x.$app_y.0-rc.1 (or a GA $app_x.$app_y.Z on a stable branch) and the langsmith-sandbox dependency range to \">=$app_x.$app_y.0-0 <$next_train.0-0\"."
    fi
    echo "::error::charts/langsmith version '$main_version' is on the $main_x.$main_y line but ships LangSmith $main_app (train $app_x.$app_y); it must be on the $allowed_lines line.$hint"
    status=1
  fi
elif [[ -n "$main_app" ]]; then
  echo "::error::charts/langsmith appVersion '$main_app' is not a LangSmith release (X.Y.Z or X.Y.ZrcN), so its release train is unknown."
  status=1
fi
expected_range=">=${runtime_x}.${runtime_y}.0-0 <${runtime_x}.$((runtime_y + 1)).0-0"
dependency="$(awk '
  /^dependencies:/ { deps = 1; next }
  deps && /^[^ -]/ { deps = 0 }
  deps && /- name: langsmith-sandbox/ { found = 1; next }
  found && /^[[:space:]]+version:/ { sub(/^[[:space:]]+version:[[:space:]]*/, ""); gsub(/"/, ""); version = $0 }
  found && /^[[:space:]]+repository:/ { sub(/^[[:space:]]+repository:[[:space:]]*/, ""); gsub(/"/, ""); repository = $0 }
  found && /^  - name:/ && !/langsmith-sandbox/ { found = 0 }
  END { print version "|" repository }
' "$main_chart/Chart.yaml")"
if [[ "$dependency" != "$expected_range|file://../langsmith-sandbox" ]]; then
  echo "::error::charts/langsmith must depend on langsmith-sandbox with version \"$expected_range\" and repository \"file://../langsmith-sandbox\" (found '${dependency}')."
  status=1
fi
if [[ "$status" -eq 0 ]]; then
  echo "langsmith and langsmith-sandbox both ship $main_app."
fi
exit "$status"
