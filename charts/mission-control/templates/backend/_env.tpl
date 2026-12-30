{{/*
The environment the backend container gets from the chart itself (everything except backend.extraEnv). It is a helper, not
inline in the StatefulSet, so the StatefulSet can check these names against backend.extraEnv before rendering it. Keep it in
step with the MC_* settings the backend reads (backend/app.py, backend/features.py).
*/}}
{{- define "missionControl.backendEnv" -}}
- name: NAMESPACE
  valueFrom:
    fieldRef:
      fieldPath: metadata.namespace
- name: MC_VERSION
  value: {{ .Chart.Version | quote }}
- name: MC_RELEASE
  value: {{ .Release.Name | quote }}
{{- $mode := include "missionControl.mode" . }}
{{- $install := (.Values.config.install | default dict) }}
{{- if $mode }}
- name: MC_MODE
  value: {{ $mode | quote }}
{{- end }}
{{- if eq $mode "install" }}
- name: MC_INSTALL_LANGSMITH_NAMESPACE
  value: {{ include "missionControl.langsmithNamespace" . | quote }}
{{- with $install.registry }}
- name: MC_INSTALL_REGISTRY
  value: {{ . | quote }}
{{- end }}
{{- with $install.registryPullSecret }}
- name: MC_INSTALL_REGISTRY_PULL_SECRET
  value: {{ . | quote }}
{{- end }}
{{- end }}
- name: BASIC_AUTH_ENABLED
  value: {{ ternary "true" "false" .Values.config.auth.enabled | quote }}
{{- if .Values.config.auth.enabled }}
- name: BASIC_AUTH_SECRET_NAME
  value: {{ include "missionControl.authSecretName" . | quote }}
- name: BACKEND_WORKLOAD_NAME
  value: {{ include "missionControl.backendWorkloadName" . | quote }}
- name: BASIC_AUTH_USERNAME
  valueFrom:
    secretKeyRef:
      name: {{ include "missionControl.authSecretName" . }}
      key: {{ .Values.config.auth.usernameKey | default "username" }}
      optional: true
- name: BASIC_AUTH_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "missionControl.authSecretName" . }}
      key: {{ .Values.config.auth.passwordKey | default "password" }}
      optional: true
{{- if .Values.config.auth.jwtSecretKey }}
- name: BASIC_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "missionControl.authSecretName" . }}
      key: {{ .Values.config.auth.jwtSecretKey }}
      optional: true
{{- else if .Values.config.auth.enabled }}
- name: BASIC_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "missionControl.jwtSecretName" . }}
      key: secret
      optional: true
{{- end }}
{{- if .Values.config.auth.enabled }}
- name: MC_REVOKED_SESSIONS_SECRET
  value: {{ include "missionControl.revokedSessionsSecretName" . | quote }}
{{- end }}
- name: SETUP_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "missionControl.setupTokenSecretName" . }}
      key: token
      optional: true
- name: SETUP_TOKEN_SECRET_NAME
  value: {{ include "missionControl.setupTokenSecretName" . | quote }}
{{- end }}
{{- if .Values.config.auth.forcePasswordLogin }}
- name: MC_FORCE_PASSWORD_LOGIN
  value: "true"
{{- end }}
{{- if .Values.config.auth.allowedOrigins }}
- name: ALLOWED_ORIGINS
  value: {{ .Values.config.auth.allowedOrigins | quote }}
{{- end }}
{{/*
config.strictReadOnly forces every feature flag off in one switch;
$strict is computed identically here and in
templates/backend/cluster-role.yaml so the RBAC granted to the
ServiceAccount and the app-layer features.require() gate the
backend enforces can never drift apart.
*/}}
{{- $strict := eq (include "missionControl.strict" .) "true" }}
{{- $features := include "missionControl.features" . | fromYaml }}
- name: MC_FEATURE_FIX_ISSUE
  value: {{ ternary "true" "false" (and $features.fixIssue (not $strict)) | quote }}
- name: MC_FEATURE_ADOPT
  value: {{ ternary "true" "false" (and $features.adopt (not $strict)) | quote }}
- name: MC_FEATURE_ALERTS
  value: {{ ternary "true" "false" (and $features.alerts (not $strict)) | quote }}
- name: MC_FEATURE_CHAT
  value: {{ ternary "true" "false" (and $features.chat (not $strict)) | quote }}
- name: MC_FEATURE_DIAGNOSTICS
  value: {{ ternary "true" "false" (and $features.diagnostics (not $strict)) | quote }}
- name: MC_FEATURE_CONFIG_SAVE
  value: {{ ternary "true" "false" (and $features.configSave (not $strict)) | quote }}
- name: MC_FEATURE_DEPLOY
  value: {{ ternary "true" "false" (and $features.deploy (not $strict)) | quote }}
- name: MC_FEATURE_DEPLOY_CLUSTER_SCOPED_RESOURCES
  value: {{ ternary "true" "false" (and (default false $features.deployClusterScopedResources) (not $strict)) | quote }}
- name: MC_FEATURE_DISCOVER
  value: {{ ternary "true" "false" (and $features.discover (not $strict)) | quote }}
- name: MC_FEATURE_DBTOOLS
  value: {{ ternary "true" "false" (and $features.dbTools (not $strict)) | quote }}
- name: MC_FEATURE_VALUES_OVERRIDE
  value: {{ ternary "true" "false" (and $features.valuesOverride (not $strict)) | quote }}
- name: MC_FEATURE_CONTENTION
  value: {{ ternary "true" "false" (and (default false $features.contention) (not $strict)) | quote }}
{{/*
The connection tests (databases, registry, identity provider) may contact private addresses, because the services
they test are normally on the VPC. On by default in install mode; elsewhere it is an explicit choice. Loopback,
link-local and cloud-metadata addresses are refused regardless (backend/test_connections.py).
*/}}
- name: MC_ALLOW_PRIVATE_TARGETS
  value: {{ ternary "true" "false" (or (eq (include "missionControl.mode" .) "install") (default false .Values.config.allowPrivateTargets)) | quote }}
{{- if and .Values.config.discoverNamespaces (not $strict) }}
- name: DISCOVER_NAMESPACES
  value: {{ .Values.config.discoverNamespaces | quote }}
{{- end }}
{{- end }}
