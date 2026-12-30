{{/*
Rules of the namespace-scoped Role. Shared by templates/backend/role.yaml (the
Mission Control namespace) and templates/backend/role-langsmith-namespace.yaml
(a separate LangSmith namespace in install mode) so the two cannot drift apart.
Output starts with a newline so callers write: rules:{{ include "missionControl.roleRules" . }}

config.strictReadOnly (or observability mode) forces every config.features.* flag
off in one switch; $strict is computed identically in every template that grants
RBAC or sets MC_FEATURE_* env vars, so the RBAC granted to the ServiceAccount and
the app-layer features.require() gate the backend enforces can never drift apart.
*/}}
{{- define "missionControl.roleRules" -}}
{{- $strict := eq (include "missionControl.strict" .) "true" }}
{{- $features := include "missionControl.features" . | fromYaml }}
{{- $secretNames := list }}
{{- $deployProducts := list "langgraph-cloud" "langgraph-dataplane" "langsmith-auth-proxy" "langsmith-observability" "mission-control" }}
{{- if (and $features.configSave (not $strict)) }}
{{- $secretNames = append $secretNames (include "missionControl.draftSecretName" .) }}
{{- range $deployProducts }}
{{- $secretNames = append $secretNames (printf "mission-control-draft-%s" .) }}
{{- end }}
{{- end }}
{{- if (and $features.deploy (not $strict)) }}
{{- $secretNames = append $secretNames (include "missionControl.deployedSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.backupSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.historySecretName" .) }}
{{- range $deployProducts }}
{{- $secretNames = append $secretNames (printf "mission-control-deployed-%s" .) }}
{{- $secretNames = append $secretNames (printf "mission-control-backup-%s" .) }}
{{- $secretNames = append $secretNames (printf "mission-control-history-%s" .) }}
{{- end }}
{{- end }}
{{- if and (eq (include "missionControl.mode" .) "install") (not $strict) }}
{{- $secretNames = append $secretNames (include "missionControl.installStateSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.licenseSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.installConfigSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.registryPullSecretName" .) }}
{{- range (splitList "," (include "missionControl.externalSecretNames" .)) }}
{{- $secretNames = append $secretNames . }}
{{- end }}
{{- end }}
{{- if (and $features.alerts (not $strict)) }}
{{- $secretNames = append $secretNames (include "missionControl.alertsConfigSecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.alertsKeySecretName" .) }}
{{- $secretNames = append $secretNames (include "missionControl.alertsLogSecretName" .) }}
{{- end }}
{{- if (and $features.valuesOverride (not $strict)) }}
{{- $secretNames = append $secretNames "mission-control-values-overrides" }}
{{- $secretNames = append $secretNames "mission-control-debug-script" }}
{{- end }}
  {{- if $secretNames }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["create"]
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["update", "delete"]
    resourceNames:
      {{- range $secretNames }}
      - {{ . }}
      {{- end }}
  {{- end }}
  {{- if (and .Values.config.auth.enabled (not $strict)) }}
  {{- if not $secretNames }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["create"]
  {{- end }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["update"]
    resourceNames:
      - {{ include "missionControl.authSecretName" . }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["update", "delete"]
    resourceNames:
      - {{ include "missionControl.ssoSecretName" . }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["delete"]
    resourceNames:
      - {{ include "missionControl.setupTokenSecretName" . }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["patch"]
    resourceNames:
      - {{ include "missionControl.revokedSessionsSecretName" . }}
  - apiGroups: ["apps"]
    resources: ["statefulsets"]
    verbs: ["patch"]
    resourceNames:
      - {{ include "missionControl.backendWorkloadName" . }}
  {{- end }}
  {{- if (and $features.fixIssue (not $strict)) }}
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["delete"]
  {{- end }}
  {{- if (and (default false $features.contention) (not $strict)) }}
  - apiGroups: [""]
    resources: ["pods/exec"]
    verbs: ["create", "get"]
  - apiGroups: [""]
    resources: ["configmaps"]
    verbs: ["create"]
  - apiGroups: [""]
    resources: ["configmaps"]
    verbs: ["update", "delete", "patch"]
    resourceNames:
      - mission-control-contention-config
  {{- if not (and $features.deploy (not $strict)) }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["create", "delete"]
  {{- end }}
  {{- end }}
  {{- if (and $features.adopt (not $strict)) }}
  - apiGroups: [""]
    resources: ["secrets", "configmaps", "serviceaccounts"]
    verbs: ["patch"]
  - apiGroups: ["apps"]
    resources: ["deployments", "statefulsets"]
    verbs: ["patch"]
  {{- end }}
  {{- if (and $features.deploy (not $strict)) }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["watch", "update", "delete"]
  - apiGroups: [""]
    resources: ["events"]
    verbs: ["create", "patch"]
  - apiGroups: [""]
    resources: ["configmaps"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: [""]
    resources: ["services", "persistentvolumeclaims", "serviceaccounts"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["apps"]
    resources: ["deployments", "statefulsets", "daemonsets"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["batch"]
    resources: ["jobs", "cronjobs"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["networking.k8s.io"]
    resources: ["ingresses", "networkpolicies"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["policy"]
    resources: ["poddisruptionbudgets"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["autoscaling"]
    resources: ["horizontalpodautoscalers"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["rbac.authorization.k8s.io"]
    resources: ["roles", "rolebindings"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["apps.langchain.ai"]
    resources: ["lgps", "lgps/finalizers", "lgps/status"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["keda.sh"]
    resources: ["scaledobjects"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["gateway.networking.k8s.io"]
    resources: ["httproutes"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["networking.istio.io"]
    resources: ["virtualservices"]
    verbs: ["create", "update", "patch", "delete"]
  - apiGroups: ["coordination.k8s.io"]
    resources: ["leases"]
    verbs: ["create", "update", "patch", "delete"]
  {{- end }}
  - apiGroups: [""]
    resources: ["secrets"]
    verbs: ["get", "list"]
{{- end }}
