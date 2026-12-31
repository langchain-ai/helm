{{- define "langsmith.walBatching.env" -}}
{{- $w := .Values.platformBackend.walBatching -}}
- name: FF_WAL_BATCHING_ENABLED
  value: "true"
- name: FF_WAL_BATCHING_ENABLED_TENANTS
  value: {{ toJson $w.enabledTenants | quote }}
- name: WAL_DIR
  value: {{ $w.dir | quote }}
- name: WAL_MAX_DISK_GB
  value: {{ $w.maxDiskGB | quote }}
- name: WAL_MAX_BATCH_MB
  value: {{ $w.maxBatchMB | quote }}
- name: WAL_MAX_BATCH_AGE_MS
  value: {{ $w.maxBatchAgeMs | quote }}
- name: WAL_TMP_BATCH_PREFIX
  value: {{ $w.tmpBatchPrefix | quote }}
- name: WAL_DRAIN_TIMEOUT_SEC
  value: {{ $w.drainTimeoutSec | quote }}
{{- if not (kindIs "invalid" $w.fsyncIntervalMs) }}
- name: WAL_FSYNC_INTERVAL_MS
  value: {{ $w.fsyncIntervalMs | quote }}
{{- end }}
{{- end -}}

{{- define "langsmith.walBatching.workerEnv" -}}
- name: WAL_WORKER_BATCH_MEMORY_BUDGET_MB
  value: {{ .Values.ingestQueue.walWorker.memoryMB | quote }}
- name: WAL_WORKER_DECODE_CONCURRENCY
  value: {{ .Values.ingestQueue.walWorker.decodeConcurrency | quote }}
{{- end -}}

{{- define "langsmith.walBatching.terminationGracePeriodSeconds" -}}
{{- $w := .values.platformBackend.walBatching -}}
{{- $httpDrain := 30 -}}
{{- range .env -}}
{{- if eq .name "SHUTDOWN_TIMEOUT_SEC" -}}
{{- if not (regexMatch "^-?[0-9]+$" (toString .value)) -}}
{{- fail "WAL batching requires a literal integer SHUTDOWN_TIMEOUT_SEC to size terminationGracePeriodSeconds." -}}
{{- end -}}
{{- if gt (int .value) 0 -}}
{{- $httpDrain = int .value -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $preStop := .values.platformBackend.deployment.lifecycle.preStop | default dict -}}
{{- $sleep := dig "exec" "command" (list) $preStop -}}
{{- $preStopBudget := int $w.preStopBudgetSec -}}
{{- if and (eq (len $sleep) 2) (eq (first $sleep) "sleep") (regexMatch "^[0-9]+$" (toString (last $sleep))) -}}
{{- $preStopBudget = max $preStopBudget (int (last $sleep)) -}}
{{- end -}}
{{- if hasKey $preStop "sleep" -}}
{{- $preStopBudget = max $preStopBudget (int $preStop.sleep.seconds) -}}
{{- end -}}
{{- max (int .values.platformBackend.deployment.terminationGracePeriodSeconds) (int $w.terminationGracePeriodSeconds) (add $preStopBudget $httpDrain (int $w.drainTimeoutSec) 10) -}}
{{- end -}}
