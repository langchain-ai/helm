{{- define "langsmith.rejectClickHouseEnv" -}}
{{- if kindIs "map" . -}}
{{- range $key, $value := . -}}
{{- if and (eq $key "name") (kindIs "string" $value) (regexMatch "^(CLICKHOUSE_|SMITHDB_MIGRATION__CLICKHOUSE__|ENABLE_CLICKHOUSE_METRICS_CRON$|FF_CH_SEARCH_ENABLED$|FEEDBACK_CONFIG_SKIP_INGEST_CH_WRITE$)" (toString $value)) -}}
{{- fail (printf "%s was removed from chart values in v0.19. Complete ClickHouse migration on v0.18 and remove this setting before upgrading." $value) -}}
{{- end -}}
{{- include "langsmith.rejectClickHouseEnv" $value -}}
{{- end -}}
{{- else if kindIs "slice" . -}}
{{- range . -}}
{{- include "langsmith.rejectClickHouseEnv" . -}}
{{- end -}}
{{- end -}}
{{- end -}}
