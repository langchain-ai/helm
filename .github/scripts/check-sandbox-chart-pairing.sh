#!/usr/bin/env bash
# Fails when charts/langsmith and charts/langsmith-sandbox would ship different
# LangSmith releases: their appVersions differ, the runtime chart pins its image
# tag, or the langsmith chart's sandbox-host tag is not its appVersion. Also checks
# that both charts are on the same minor line, and that charts/langsmith depends on
# charts/langsmith-sandbox, whose templates render the same-cluster runtime, with
# the range for that line.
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
