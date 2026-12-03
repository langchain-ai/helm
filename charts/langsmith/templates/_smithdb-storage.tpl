{{- define "langsmith.smithdb.bundledMetastore" -}}
{{- if not .Values.smithdb.config.existingSecretName -}}true{{- end -}}
{{- end -}}

{{- define "langsmith.smithdb.bundledMetastoreHost" -}}
{{- printf "%s-%s.%s.svc.%s" (include "langsmith.fullname" .) .Values.postgres.name (.Values.namespace | default .Release.Namespace) .Values.clusterDomain -}}
{{- end -}}

{{- define "langsmith.smithdb.bundledMetastoreDatabase" -}}smithdb{{- end -}}

{{- define "langsmith.smithdb.bundledObjectStore" -}}
{{- if and (eq (lower .Values.smithdb.config.objectStore.type) "s3") (not .Values.smithdb.config.objectStore.bucket) (eq (include "langsmith.blobStorage.bundled" .) "true") -}}true{{- end -}}
{{- end -}}
